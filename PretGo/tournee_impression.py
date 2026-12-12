"""Feuille imprimable de la tournee du jour (PretGo).

Le rendu papier est construit ici, hors Flask et sans navigateur : les
sections par zone, les lignes par eleve et la pagination A4 sont calculees en
millimetres. Le gabarit ne fait ensuite qu'afficher le modele.

Le decoupage retenu est **par zone, heures a l'interieur** : c'est le plus
utile en marchant, puisqu'il evite de traverser le lycee dans les deux sens.
Les zones apparaissent dans l'ordre de leur premiere visite, et les arrets
d'une zone restent tries par heure. Chaque en-tete de zone rappelle les
horaires couverts, pour ne jamais faire croire a un ordre de passage
chronologique global.

Aucune donnee n'est lue ni ecrite ici : le modele est construit a partir du
resultat de tournee deja serialise et de la disposition de l'etablissement.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Iterable, Optional

from tournee_lib import Layout, zone_for_room

# Sections : une zone inconnue tombe dans la zone par defaut de la disposition
# (« Cas particuliers / ADMIN »), comme sur l'ecran de configuration.
SECTION_SANS_ZONE = "Tournée de la journée"
# Personnes sans salle connue : section separee en fin de feuille, sans heure
# ni salle inventees. La raison est ecrite sur leur ligne.
SECTION_SANS_SALLE = "Sans salle — à localiser"
SANS_SALLE_TYPE = "sans_salle"

# Mesures de la feuille A4 portrait : 210 x 297 mm, marges 12 mm.
PAGE_HEIGHT_MM = 297.0
PAGE_MARGIN_MM = 12.0
CONTENT_HEIGHT_MM = PAGE_HEIGHT_MM - 2 * PAGE_MARGIN_MM  # 273 mm

# En-tetes de page : le document complet sur la premiere page, une suite
# compacte sur les suivantes.
HEADER_FIRST_MM = 54.0
HEADER_CONTINUED_MM = 15.0
FOOTER_MM = 6.0
# Marge de securite : les hauteurs de ligne sont estimees, pas mesurees.
PAGE_SAFETY_MM = 8.0

# Blocs d'une section : titre + resume, puis en-tete de tableau.
SECTION_TITLE_MM = 11.5
TABLE_HEAD_MM = 5.5
# Marge basse de `.zone` dans la feuille de style : elle compte dans la page.
SECTION_GAP_MM = 4.0

# Ligne de tableau : 9,5 pt interligne 1,3 et 0,75 mm de marge par cellule.
LINE_HEIGHT_MM = 4.4
ROW_PADDING_MM = 1.7
MAX_CELL_LINES = 3

# Largeur utile des colonnes en caracteres, calibree sur Arial 9,5 pt et les
# largeurs fixees dans la feuille de style. Volontairement prudente : mieux
# vaut une ligne de plus qu'un texte qui deborde.
COLUMN_CHARS = {
    "salle": 9,
    "professeur": 18,
    "classe": 9,
    "eleve": 20,
    "materiel": 15,
}
# Tableau « Sans salle » : Personne | Classe / fonction | Matériel | Motif.
COLUMN_CHARS_SANS_SALLE = {
    "personne": 28,
    "classe": 14,
    "materiel": 16,
    "motif": 26,
}

EMPTY_TEACHER = "—"
EMPTY_ROOM = "Salle non précisée"
EMPTY_CLASS = "Classe inconnue"
EMPTY_MATERIEL = "Matériel non précisé"
EMPTY_TIME = "—"
EMPTY_STOP = "Aucun élève dans cet arrêt"


def _clean(value: Any) -> str:
    """Texte sur une seule ligne : les retours saisis ne cassent pas la page."""
    return " ".join(str(value or "").split())


def _sort_key(text: str) -> str:
    return _clean(text).casefold()


def estimer_lignes(texte: str, capacite: int) -> int:
    """Nombre de lignes qu'occupe `texte` dans une colonne de `capacite` signes.

    La coupe est faite aux espaces ; un mot plus long que la colonne est
    coupe proprement (le CSS autorise la cesure des mots longs). Le resultat
    est plafonne : la feuille de style limite aussi la cellule a trois lignes
    avec une ellipse, mais aucun nom reel n'atteint cette limite.
    """
    if capacite <= 0:
        return 1
    texte = _clean(texte)
    if not texte:
        return 1
    lignes = 1
    courant = 0
    for mot in texte.split():
        longueur = len(mot)
        if courant and courant + 1 + longueur <= capacite:
            courant += 1 + longueur
            continue
        if courant:
            lignes += 1
        courant = longueur
        while courant > capacite:
            lignes += 1
            courant -= capacite
    return max(1, min(lignes, MAX_CELL_LINES))


def hauteur_ligne(
    row: dict[str, Any],
    colonnes: Optional[dict[str, int]] = None,
) -> float:
    """Hauteur d'une ligne de tableau, en millimetres."""
    lignes = 1
    for colonne, capacite in (colonnes or COLUMN_CHARS).items():
        lignes = max(lignes, estimer_lignes(str(row.get(colonne) or ""), capacite))
    return lignes * LINE_HEIGHT_MM + ROW_PADDING_MM


def _heure(start: Any, end: Any) -> str:
    debut = _clean(start)
    fin = _clean(end)
    if debut and fin and fin != debut:
        return f"{debut}–{fin}"
    return debut or EMPTY_TIME


def _materiel(entry: dict[str, Any]) -> str:
    items = [str(item).strip() for item in (entry.get("materiel") or []) if str(item).strip()]
    return " + ".join(items) or EMPTY_MATERIEL


def _classe(entry: dict[str, Any]) -> str:
    return (
        _clean(entry.get("class"))
        or _clean(entry.get("personnel_label"))
        or EMPTY_CLASS
    )


def lignes_arrets(stops: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par eleve et par arret, dans l'ordre des arrets fournis.

    Toutes les informations utiles de l'ecran sont conservees : heure, salle,
    professeur, classe (ou categorie de personnel), eleve et materiel.
    """
    rows: list[dict[str, Any]] = []
    for stop in stops:
        start = stop.get("start")
        end = stop.get("end")
        salle = _clean(stop.get("room")) or EMPTY_ROOM
        entries = list(stop.get("students") or [])
        if not entries:
            # Un arret sans eleve reste visible et cochable : il ne doit pas
            # disparaitre de la feuille tout en etant compte dans l'en-tete.
            entries = [
                {
                    "name": EMPTY_STOP,
                    "class": EMPTY_TIME,
                    "materiel": [],
                }
            ]
        for entry in entries:
            row = {
                "heure": _heure(start, end),
                "salle": salle,
                "professeur": _clean(entry.get("teacher")) or EMPTY_TEACHER,
                "classe": _classe(entry),
                "eleve": _clean(entry.get("name")),
                "materiel": _materiel(entry),
                # Cle de tri stable : heure de l'arret, puis salle.
                "_start": _clean(start),
                "_room": salle,
            }
            row["hauteur_mm"] = hauteur_ligne(row)
            rows.append(row)
    return rows


def lignes_sans_salle(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par personne sans salle connue, avec la raison sur sa ligne.

    Aucune heure ni salle n'est inventee : la colonne Salle dit « Salle
    inconnue » et la colonne Motif reprend la raison reelle (pas d'emploi du
    temps, doublon d'identifiant, salle absente de l'EDT).
    """
    rows: list[dict[str, Any]] = []
    for entry in entries:
        raison = _clean(entry.get("sans_salle_raison")) or _clean(
            entry.get("recommendation")
        )
        motif = f"{EMPTY_ROOM} — {raison}" if raison else EMPTY_ROOM
        note = _clean(entry.get("duplicate_note"))
        if note:
            motif = f"{motif} · {note}"
        row = {
            "heure": EMPTY_TIME,
            "salle": EMPTY_ROOM,
            "personne": _clean(entry.get("name")) or EMPTY_TEACHER,
            "classe": _classe(entry),
            "materiel": _materiel(entry),
            "motif": motif,
            "_start": "",
            "_room": EMPTY_ROOM,
        }
        row["hauteur_mm"] = hauteur_ligne(row, COLUMN_CHARS_SANS_SALLE)
        rows.append(row)
    return rows


def _zone_key(zone: Any, layout: Optional[Layout]) -> str:
    if zone is None:
        if layout is not None:
            return "default:" + _sort_key(layout.default_zone or layout.default_name)
        return "default:" + SECTION_SANS_ZONE
    return "zone:" + (_sort_key(getattr(zone, "id", "")) or _sort_key(getattr(zone, "nom", "")))


def _zone_name(zone: Any, layout: Optional[Layout]) -> str:
    if zone is None:
        if layout is not None:
            return _clean(layout.default_name) or SECTION_SANS_ZONE
        return SECTION_SANS_ZONE
    return _clean(getattr(zone, "nom", "")) or _clean(getattr(zone, "id", "")) or SECTION_SANS_ZONE


def construire_sections(
    stops: list[dict[str, Any]], layout: Optional[Layout]
) -> list[dict[str, Any]]:
    """Decoupe les arrets en sections par zone, heures a l'interieur.

    L'ordre des sections suit la premiere visite de chaque zone dans la
    tournee triee ; l'ordre des arrets dans une section reste chronologique.
    Sans disposition enregistree, une seule section chronologique est produite.
    """
    sections: dict[str, dict[str, Any]] = {}
    for stop in stops:
        room = _clean(stop.get("room"))
        zone = zone_for_room(room, layout) if layout is not None else None
        cle = _zone_key(zone, layout)
        section = sections.get(cle)
        if section is None:
            section = {"zone": _zone_name(zone, layout), "arrets": [], "rows": []}
            sections[cle] = section
        section["arrets"].append(stop)
        section["rows"].extend(lignes_arrets([stop]))

    result: list[dict[str, Any]] = []
    for section in sections.values():
        rows = sorted(
            section["rows"],
            key=lambda row: (row["_start"] or "99:99", _sort_key(row["_room"])),
        )
        debuts = [_clean(stop.get("start")) for stop in section["arrets"]]
        debuts = [value for value in debuts if value]
        fins = [
            _clean(stop.get("end")) or _clean(stop.get("start"))
            for stop in section["arrets"]
        ]
        fins = [value for value in fins if value]
        plage = ""
        if debuts:
            plage = f"{min(debuts)}–{max(fins) if fins else max(debuts)}"
        arrets = len(section["arrets"])
        eleves = len(rows)
        recap = (
            f"{arrets} arrêt{'s' if arrets != 1 else ''} · "
            f"{eleves} élève{'s' if eleves != 1 else ''}"
        )
        if plage:
            recap += f" · {plage}"
        result.append({"zone": section["zone"], "recap": recap, "rows": rows})
    return result


def _capacite(premiere: bool) -> float:
    """Hauteur utile d'une page, en-tete, pied et marge de securite deduits."""
    return CONTENT_HEIGHT_MM - FOOTER_MM - PAGE_SAFETY_MM - (
        HEADER_FIRST_MM if premiere else HEADER_CONTINUED_MM
    )


def _new_page(premiere: bool) -> dict[str, Any]:
    return {
        "sections": [],
        "used_mm": 0.0,
        "capacity_mm": _capacite(premiere),
        "premiere": premiere,
    }


def paginer(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Repartit les sections sur des pages A4, sans couper une ligne.

    Une section qui tient sur une page ne commence jamais en bas de page : si
    la place restante est insuffisante, elle passe entiere a la page suivante.
    Une section plus longue qu'une page est coupee entre deux lignes, avec un
    titre « (suite) » et les en-tetes de colonnes repete(e)s.
    """
    pages: list[dict[str, Any]] = []
    page = _new_page(True)
    pages.append(page)

    for section in sections:
        rows = list(section.get("rows") or [])
        zone = section.get("zone") or SECTION_SANS_ZONE
        recap = section.get("recap") or ""
        suite = False
        while True:
            # Une section qui suit une autre paie la marge basse de `.zone`.
            gap = SECTION_GAP_MM if page["sections"] else 0.0
            reste = page["capacity_mm"] - page["used_mm"]
            cout_section = gap + SECTION_TITLE_MM + TABLE_HEAD_MM + sum(
                row["hauteur_mm"] for row in rows
            )
            if (
                page["sections"]
                and reste < cout_section
                # Elle tient seule sur une page de suite : on ne la coupe pas.
                and cout_section <= _capacite(False)
            ):
                page = _new_page(False)
                pages.append(page)
                continue

            disponible = (
                page["capacity_mm"]
                - page["used_mm"]
                - gap
                - SECTION_TITLE_MM
                - TABLE_HEAD_MM
            )
            prises: list[dict[str, Any]] = []
            utilise = 0.0
            for row in rows:
                if prises and utilise + row["hauteur_mm"] > disponible:
                    break
                if not prises and row["hauteur_mm"] > disponible:
                    # Ligne plus haute que la page restante : elle passe seule
                    # sur la page suivante plutot que d'etre coupee.
                    if page["sections"] or page["used_mm"]:
                        break
                prises.append(row)
                utilise += row["hauteur_mm"]
            if not prises:
                page = _new_page(False)
                pages.append(page)
                continue

            page["sections"].append(
                {
                    "zone": zone,
                    "recap": recap,
                    "suite": suite,
                    "rows": prises,
                    "type": section.get("type", ""),
                }
            )
            page["used_mm"] += gap + SECTION_TITLE_MM + TABLE_HEAD_MM + utilise
            rows = rows[len(prises) :]
            suite = True
            if rows:
                # La suite de la section continue sur la page suivante, avec
                # son titre « (suite) » et les en-tetes de colonnes.
                page = _new_page(False)
                pages.append(page)
                continue
            break

    total = len(pages)
    for numero, item in enumerate(pages, start=1):
        item["numero"] = numero
        item["total"] = total
    return pages


def construire_modele(
    data: Optional[dict[str, Any]],
    layout: Optional[Layout],
    *,
    day: dt.date,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    full_day: bool,
    generated_at: dt.datetime,
    tri_label: str = "",
) -> dict[str, Any]:
    """Modele complet de la feuille : en-tete, sections et pages numerotees."""
    stops = list((data or {}).get("stops") or [])
    sections = construire_sections(stops, layout)
    # Les personnes sans salle connue restent sur le papier, dans une section
    # a part : ni heure ni salle inventees, la raison est sur leur ligne.
    rows_sans_salle = lignes_sans_salle((data or {}).get("sans_salle") or [])
    if rows_sans_salle:
        personnes = len(rows_sans_salle)
        sections.append(
            {
                "zone": SECTION_SANS_SALLE,
                "recap": (
                    f"{personnes} personne{'s' if personnes != 1 else ''} "
                    "sans salle connue · à localiser sur place"
                ),
                "rows": rows_sans_salle,
                "type": SANS_SALLE_TYPE,
            }
        )
    pages = paginer(sections) if sections else []
    salles = {_clean(stop.get("room")) for stop in stops if _clean(stop.get("room"))}
    eleves = sum(len(stop.get("students") or []) for stop in stops)
    plage = ""
    if day_start is not None and day_end is not None:
        plage = f"{day_start.strftime('%H:%M')}–{day_end.strftime('%H:%M')}"

    partiel = None
    if data and data.get("truncated"):
        partiel = {"count": data.get("count") or 0, "total": data.get("total") or 0}

    tri = _clean(tri_label)
    if tri and layout is not None:
        tri = f"{tri} · regroupé par zone"
    return {
        "etablissement": _clean(getattr(layout, "etablissement", "") if layout else ""),
        "date": day.strftime("%d/%m/%Y"),
        "date_iso": day.isoformat(),
        "plage": plage,
        "journee_complete": bool(full_day),
        "genere_le": generated_at.strftime("%d/%m/%Y %H:%M"),
        "tri": tri,
        "nb_salles": len(salles),
        "nb_arrets": len(stops),
        "nb_eleves": eleves,
        "partiel": partiel,
        "nb_sans_salle": len(rows_sans_salle),
        "sections": sections,
        "pages": pages,
        "nb_pages": len(pages),
    }
