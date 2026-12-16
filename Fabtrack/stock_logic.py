"""Règles communes du module Stock FabTrack.

Unités harmonisées avec les saisies d'activités (g, m², feuilles, pièces),
statuts d'alerte et conversions explicites pour les saisies en planches ou en
bobines. Aucune conversion implicite n'est faite ici : l'appelant choisit un
mode de saisie explicite et reçoit la quantité dans l'unité de calcul.
"""

import math

# (nom canonique, symbole, famille, ordre)
CANONICAL_UNITS = (
    ('g', 'g', 'poids', 10),
    ('m²', 'm²', 'surface', 20),
    ('feuilles', 'feuilles', 'feuille', 30),
    ('pièces', 'pièces', 'piece', 40),
)
CANONICAL_UNIT_NAMES = tuple(unit[0] for unit in CANONICAL_UNITS)

# Alias reconnus pour la migration et la compatibilité des saisies.
# valeur : (unité canonique, facteur de conversion vers l'unité canonique)
_UNIT_FACTORS = {
    'g': ('g', 1.0),
    'gr': ('g', 1.0),
    'gramme': ('g', 1.0),
    'grammes': ('g', 1.0),
    'kg': ('g', 1000.0),
    'kilogramme': ('g', 1000.0),
    'kilogrammes': ('g', 1000.0),
    'mg': ('g', 0.001),
    'milligramme': ('g', 0.001),
    'milligrammes': ('g', 0.001),
    'm²': ('m²', 1.0),
    'm2': ('m²', 1.0),
    'metrecarre': ('m²', 1.0),
    'metrescarres': ('m²', 1.0),
    'mètrecarré': ('m²', 1.0),
    'mètrescarrés': ('m²', 1.0),
    'cm²': ('m²', 0.0001),
    'cm2': ('m²', 0.0001),
    'mm²': ('m²', 0.000001),
    'mm2': ('m²', 0.000001),
    'feuille': ('feuilles', 1.0),
    'feuilles': ('feuilles', 1.0),
    'pièce': ('pièces', 1.0),
    'pièces': ('pièces', 1.0),
    'piece': ('pièces', 1.0),
    'pieces': ('pièces', 1.0),
    'unité': ('pièces', 1.0),
    'unités': ('pièces', 1.0),
    'unite': ('pièces', 1.0),
    'unites': ('pièces', 1.0),
    'pce': ('pièces', 1.0),
    'pcs': ('pièces', 1.0),
    'bobine': ('pièces', 1.0),
    'bobines': ('pièces', 1.0),
    'rouleau': ('pièces', 1.0),
    'rouleaux': ('pièces', 1.0),
    'sac': ('pièces', 1.0),
    'sacs': ('pièces', 1.0),
    'tube': ('pièces', 1.0),
    'tubes': ('pièces', 1.0),
    'lot': ('pièces', 1.0),
    'lots': ('pièces', 1.0),
}
BOARD_UNITS = ('planche', 'planches', 'panneau', 'panneaux')

STATUS_META = {
    'deficit': {
        'label': 'Déficit',
        'symbol': '⛔',
        'badge': 'bg-danger',
        'widget': 'error',
    },
    'vide': {
        'label': 'Vide',
        'symbol': '⛔',
        'badge': 'bg-danger',
        'widget': 'error',
    },
    'faible': {
        'label': 'Faible',
        'symbol': '⚠',
        'badge': 'bg-warning text-dark',
        'widget': 'warning',
    },
    'ok': {
        'label': 'OK',
        'symbol': '',
        'badge': 'bg-success',
        'widget': 'ok',
    },
}


def _norm_key(value):
    text = str(value or '').strip().lower()
    for char in ('\u00a0', '\u202f'):
        text = text.replace(char, ' ')
    return ''.join(text.split())


def unit_alias(value):
    """Retourne (unité canonique, facteur) ou None si l'unité est inconnue."""
    return _UNIT_FACTORS.get(_norm_key(value))


def normalize_unit(value):
    """Retourne l'unité canonique correspondante, ou la valeur nettoyée."""
    clean = str(value or '').strip()
    alias = unit_alias(clean)
    return alias[0] if alias else clean


def is_canonical_unit(value):
    return str(value or '').strip() in CANONICAL_UNIT_NAMES


def is_board_unit(value):
    return _norm_key(value) in BOARD_UNITS


def unit_label(value):
    """Symbole lisible pour l'affichage d'une unité."""
    alias = unit_alias(value)
    if alias:
        return alias[0]
    clean = str(value or '').strip()
    return clean or '—'


def classify_stock_status(quantite, minimum=None):
    """Statut d'un article : deficit, vide, faible ou ok.

    Règle : déficit dès que la quantité est négative, vide à zéro, faible dès
    que la quantité positive est inférieure ou égale au seuil renseigné.
    Sans seuil, seuls le déficit et le vide déclenchent une alerte.
    """
    try:
        q = float(quantite if quantite is not None else 0)
    except (TypeError, ValueError):
        q = 0.0
    if q < 0:
        return 'deficit'
    if q == 0:
        return 'vide'
    if minimum is not None:
        try:
            seuil = float(minimum)
        except (TypeError, ValueError):
            seuil = None
        if seuil is not None and q <= seuil:
            return 'faible'
    return 'ok'


def is_stock_alert(quantite, minimum=None):
    return classify_stock_status(quantite, minimum) != 'ok'


def board_surface_m2(longueur_cm, largeur_cm):
    """Surface d'une planche en m², ou None si les dimensions sont invalides."""
    try:
        longueur = float(longueur_cm)
        largeur = float(largeur_cm)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(longueur) and math.isfinite(largeur)):
        return None
    if longueur <= 0 or largeur <= 0:
        return None
    return (longueur * largeur) / 10000.0


def estimated_boards(quantite, longueur_cm, largeur_cm):
    """Équivalent estimé en planches de la dimension donnée, ou None."""
    surface = board_surface_m2(longueur_cm, largeur_cm)
    if surface is None:
        return None
    try:
        q = float(quantite if quantite is not None else 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(q):
        return None
    return q / surface


def estimated_spools(quantite_g, poids_bobine_g):
    """Équivalent estimé en bobines pour une matière en grammes, ou None."""
    try:
        q = float(quantite_g if quantite_g is not None else 0)
        poids = float(poids_bobine_g)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(q) and math.isfinite(poids)) or poids <= 0:
        return None
    return q / poids


def stock_warning_for_missing_article(material_name):
    return (
        "Stock non déduit : aucun article de stock n'est relié au matériau "
        f"« {material_name} »."
    )


def stock_warning_for_unit(article_name, unit, reason=''):
    detail = f" ({reason})" if reason else ""
    return (
        f"Stock non déduit pour « {article_name} » : unité « {unit} » "
        f"non convertible avec les saisies d'activités{detail}."
    )


def stock_warning_for_quantity(article_name, material_name=''):
    mat = f" pour le matériau « {material_name} »" if material_name else ''
    return (
        f"Stock non déduit pour « {article_name} » : quantité consommée "
        f"absente ou nulle{mat}."
    )


def consumed_quantity_for_unit(action, stock_unit):
    """Quantité consommée dans l'unité canonique du stock.

    Retourne un couple (quantité, raison). La quantité vaut None quand la
    déduction ne peut pas se faire sans supposer une conversion : unité non
    convertible, unité de saisie absente ou incohérente, valeur absente.
    """
    raw_stock_unit = str(stock_unit or '').strip()
    if raw_stock_unit in CANONICAL_UNIT_NAMES:
        unit = raw_stock_unit
    else:
        alias = unit_alias(raw_stock_unit)
        # Un alias avec un facteur différent de 1 (kg, cm²...) exigerait une
        # conversion de quantité : on refuse plutôt que de mal déduire.
        if not alias or alias[1] != 1.0:
            return None, f"unité de stock « {stock_unit} » hors référentiel"
        unit = alias[0]

    def _num(key):
        value = action.get(key)
        if value is None or value == '':
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    if unit == 'g':
        poids = _num('poids_grammes')
        if poids is not None and poids > 0:
            return poids, ''
        return None, 'poids_grammes absent'

    if unit == 'm²':
        surface = _num('surface_m2')
        if surface is not None and surface > 0:
            return surface, ''
        return None, 'surface_m2 absente'

    if unit == 'feuilles':
        for key in ('nb_feuilles', 'nb_feuilles_plastique'):
            feuilles = _num(key)
            if feuilles is not None and feuilles > 0:
                return feuilles, ''
        return None, 'nombre de feuilles absent'

    if unit == 'pièces':
        action_unit = normalize_unit(action.get('unite'))
        if action_unit == 'occurrences' or _norm_key(action.get('unite')) == 'occurrences':
            return None, "unité de saisie « occurrences » (multiplicateur)"
        if action_unit != 'pièces':
            return None, (
                "unité de saisie "
                f"« {action.get('unite') or 'non renseignée'} » incompatible"
            )
        quantite = _num('quantite')
        if quantite is not None and quantite > 0:
            return quantite, ''
        return None, 'quantité absente'

    return None, 'conversion impossible'


def entry_quantity_in_unit(data, article_unit, *, longueur_cm=None,
                           largeur_cm=None, poids_bobine_g=None):
    """Calcule une quantité de mouvement selon un mode de saisie explicite.

    Modes acceptés :
    - ``quantite`` (défaut) : la valeur ``quantite`` est déjà dans l'unité de
      l'article ;
    - ``planches`` : ``nombre_planches`` x surface unitaire (L x l), pour un
      article suivi en m² ;
    - ``bobines`` : ``nombre_bobines`` x ``poids_bobine_g``, pour un article
      suivi en g.

    Retourne (quantité, erreur). Aucune autre conversion n'est acceptée.
    """
    unit = normalize_unit(article_unit)
    mode = str(data.get('saisie_mode') or 'quantite').strip().lower()
    if mode in ('', 'unite', 'quantité', 'quantite'):
        mode = 'quantite'

    try:
        if mode == 'quantite' or mode == 'quantité':
            raw = data.get('quantite')
            if raw is None or raw == '':
                return None, 'Quantité requise'
            qty = float(raw)
            if not math.isfinite(qty) or qty <= 0:
                return None, 'Quantité invalide (doit être supérieure à 0)'
            return qty, None

        if mode in ('planche', 'planches', 'panneau', 'panneaux', 'surface_planches'):
            if unit != 'm²':
                return None, "La saisie en planches est réservée aux articles suivis en m²"
            raw_nb = data.get('nombre_planches', data.get('quantite_planches'))
            if raw_nb is None or raw_nb == '':
                return None, 'Nombre de planches requis'
            nb = float(raw_nb)
            if not math.isfinite(nb) or nb <= 0:
                return None, 'Nombre de planches invalide (doit être supérieur à 0)'
            l_cm = data.get('longueur_cm') if data.get('longueur_cm') not in (None, '') else longueur_cm
            w_cm = data.get('largeur_cm') if data.get('largeur_cm') not in (None, '') else largeur_cm
            surface = board_surface_m2(l_cm, w_cm)
            if surface is None:
                return None, 'Dimensions de la planche requises (longueur et largeur en cm, positives)'
            return nb * surface, None

        if mode in ('bobine', 'bobines', 'bobine_g'):
            if unit != 'g':
                return None, "La saisie en bobines est réservée aux articles suivis en g"
            raw_nb = data.get('nombre_bobines', data.get('quantite_bobines'))
            if raw_nb is None or raw_nb == '':
                return None, 'Nombre de bobines requis'
            nb = float(raw_nb)
            if not math.isfinite(nb) or nb <= 0:
                return None, 'Nombre de bobines invalide (doit être supérieur à 0)'
            raw_poids = data.get('poids_bobine_g')
            if raw_poids in (None, ''):
                raw_poids = poids_bobine_g
            if raw_poids in (None, ''):
                return None, "Poids d'une bobine requis (en g)"
            poids = float(raw_poids)
            if not math.isfinite(poids) or poids <= 0:
                return None, "Poids d'une bobine invalide (doit être supérieur à 0)"
            return nb * poids, None
    except (TypeError, ValueError):
        return None, 'Valeur numérique invalide'

    return None, f'Mode de saisie inconnu : {mode}'
