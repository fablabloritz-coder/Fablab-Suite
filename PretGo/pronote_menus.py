"""Lecture des menus Pronote, en lecture seule.

Ce module reprend la requete validee dans ``tools/pronote/whereis.py`` :
``PageMenus`` onglet 10, payload date du lundi, contrôle de
``dataSec.Signature.Erreur`` et lecture de ``ListeJours``. Il ajoute les
allergenes et les labels qualite, qui sont deux champs Pronote distincts, et
regroupe les plats par categorie.

Aucune ecriture n'est faite : le client Pronote est seulement interroge en
lecture. Un refus de droits est remonte avec un message actionnable ; le
message Pronote brut reste dans le journal serveur.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import Any, Callable, Optional

from pronote_config import CONFIGURE_HINT
from pronote_tournee import PronoteNotConfigured, PronoteUnavailable, build_client

logger = logging.getLogger(__name__)

MENUS_TAB = 10
UNAVAILABLE_MESSAGE = (
    f"Pronote injoignable, menus indisponibles. {CONFIGURE_HINT}"
)
NOT_CONFIGURED_MESSAGE = f"Pronote n'est pas configuré. {CONFIGURE_HINT}"
MENU_FORBIDDEN_MESSAGE = (
    "Pronote a refusé l'accès aux menus. Le droit « consulter le menu » est "
    "probablement manquant : faites-le accorder par l'administrateur Pronote, "
    "puis réessayez dans PretGo → Réglages → Connexion Pronote. Si le droit "
    "est déjà accordé, vérifiez la connexion Pronote."
)
INVALID_RESPONSE_MESSAGE = "Réponse Pronote inattendue pour les menus."
FRENCH_WEEKDAYS = (
    "lundi",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
)
DISH_LABELS = {
    0: "Entrée",
    1: "Plat",
    2: "Accompagnement",
    3: "Boisson",
    4: "Dessert",
    5: "Fromage",
}
DEFAULT_DISH_LABEL = "Autre"


class MenusError(Exception):
    """Erreur de menus porteuse d'un code HTTP et d'un code JSON."""

    code = "menus_error"
    status = 503

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status


class MenusAccessDenied(MenusError):
    """Le compte Pronote n'a pas le droit « consulter le menu »."""

    code = "menu_forbidden"
    status = 403


class MenusUnavailable(MenusError):
    """Pronote est absent, mal configure ou n'a pas repondu."""

    code = "pronote_unavailable"
    status = 503


class MenusResponseError(MenusError):
    """Pronote a repondu, mais pas avec la structure attendue."""

    code = "pronote_invalid_response"
    status = 502


@dataclass(frozen=True)
class MenusGateway:
    """Passerelle injectee : aucune dependance reseau dans les tests.

    ``fetch_week`` recoit le lundi de la semaine et retourne le dict deja
    serialisable produit par ce module.
    """

    fetch_week: Callable[[dt.date], dict[str, Any]]


def _value(value: Any, default: Any = None) -> Any:
    if isinstance(value, dict):
        if "V" in value:
            return value.get("V")
        if "L" in value:
            return value.get("L")
    return default if value is None else value


def _label(value: Any, default: str = "") -> str:
    if isinstance(value, str):
        return value.strip() or default
    if isinstance(value, dict):
        for key in ("L", "label", "name"):
            text = value.get(key)
            if isinstance(text, str) and text.strip():
                return text.strip()
        if "V" in value:
            return _label(value.get("V"), default)
    if value is None:
        return default
    return str(value).strip() or default


def _clean(value: Any, limit: int = 200) -> str:
    text = " ".join(str(value).replace("\r", " ").replace("\n", " ").split())
    return text if len(text) <= limit else text[:limit] + "..."


def _elements(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if "V" in value:
            return _elements(value.get("V"))
        if any(key in value for key in ("N", "L", "G", "id", "label")):
            return [value]
        for key in (
            "ListeJours",
            "listeJours",
            "ListeRepas",
            "listeRepas",
            "ListePlats",
            "listePlats",
            "ListeAliments",
            "listeAliments",
            "ListeAllergenes",
            "listeAllergenes",
            "Listelabels",
            "ListeLabels",
            "listeLabels",
        ):
            if key in value:
                return _elements(value.get(key))
    return []


def _data_of(response: Any) -> dict[str, Any]:
    if not isinstance(response, dict):
        return {}
    data_sec = response.get("dataSec")
    if not isinstance(data_sec, dict):
        return {}
    data = data_sec.get("data")
    return data if isinstance(data, dict) else {}


def _response_data(response: Any) -> dict[str, Any]:
    data = _data_of(response)
    if data:
        return data
    return response if isinstance(response, dict) else {}


def _pronote_date(day: dt.date) -> str:
    return f"{day.day}/{day.month}/{day.year} 0:0:0"


def _parse_date(value: Any) -> Optional[dt.date]:
    raw = _value(value)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _as_int(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = " ".join(str(value).split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _first_list(data: dict[str, Any], keys: tuple[str, ...]) -> list[Any]:
    for key in keys:
        if key in data:
            return _elements(data.get(key))
    return []


def _reference_map(entries: list[Any]) -> dict[str, str]:
    reference: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        identifier = str(entry.get("N") or entry.get("id") or "").strip()
        label = _label(entry.get("L") or entry.get("label"), "")
        if identifier and label:
            reference[identifier] = label
    return reference


def _labels_from(value: Any, reference: dict[str, str]) -> list[str]:
    labels: list[str] = []
    for entry in _elements(value):
        label = ""
        if isinstance(entry, str):
            label = entry.strip()
        elif isinstance(entry, dict):
            label = _label(entry.get("L") or entry.get("label"), "")
            if not label:
                identifier = str(entry.get("N") or entry.get("id") or "").strip()
                label = reference.get(identifier, "")
        if label:
            labels.append(label)
    return _dedupe(labels)


def _meal_kind(value: Any) -> tuple[str, str]:
    kind = _as_int(value, 0)
    if kind == 1:
        return "soir", "Dîner"
    return "midi", "Déjeuner"


def _dish_category(value: Any) -> tuple[int, str]:
    kind = _as_int(value, -1)
    return kind, DISH_LABELS.get(kind, DEFAULT_DISH_LABEL)


def fetch_menu_week(client: Any, week_start: dt.date) -> dict[str, Any]:
    """Lit une semaine de menus via ``PageMenus`` (lecture seule).

    ``week_start`` est ramene au lundi. Les jours hors de cette semaine sont
    ignores, meme si Pronote en renvoie davantage.
    """
    monday = week_start - dt.timedelta(days=week_start.weekday())
    payload = {"date": {"_T": 7, "V": _pronote_date(monday)}}
    try:
        response = client.post("PageMenus", MENUS_TAB, payload)
    except Exception as exc:  # noqa: BLE001
        raise MenusUnavailable(UNAVAILABLE_MESSAGE) from exc

    if not isinstance(response, dict):
        raise MenusResponseError(INVALID_RESPONSE_MESSAGE)

    signature = (
        response.get("dataSec", {}).get("Signature")
        if isinstance(response.get("dataSec"), dict)
        else None
    )
    if isinstance(signature, dict) and signature.get("Erreur"):
        # Le message Pronote peut être technique ou en anglais : il reste dans
        # le journal serveur, jamais dans la réponse rendue au navigateur.
        message = signature.get("MessageErreur") or "refus sans message"
        logger.warning(
            "Pronote a refusé l'accès aux menus : %s", _clean(message, 200)
        )
        raise MenusAccessDenied(MENU_FORBIDDEN_MESSAGE) from None

    data = _response_data(response)
    if not data:
        raise MenusResponseError(INVALID_RESPONSE_MESSAGE)

    allergens_ref = _reference_map(
        _first_list(data, ("ListeAllergenes", "listeAllergenes"))
    )
    labels_ref = _reference_map(
        _first_list(data, ("Listelabels", "ListeLabels", "listeLabels"))
    )

    days: list[dict[str, Any]] = []
    for day_data in _first_list(data, ("ListeJours", "listeJours")):
        if not isinstance(day_data, dict):
            continue
        day = _parse_date(day_data.get("Date"))
        if day is None or not (monday <= day <= monday + dt.timedelta(days=6)):
            continue

        meals: list[dict[str, Any]] = []
        for meal in _first_list(day_data, ("ListeRepas", "listeRepas")):
            if not isinstance(meal, dict):
                continue
            meal_kind, default_label = _meal_kind(meal.get("G"))
            dishes: list[dict[str, Any]] = []
            dish_index: dict[tuple[int, str], dict[str, Any]] = {}
            for dish in _first_list(meal, ("ListePlats", "listePlats")):
                if not isinstance(dish, dict):
                    continue
                dish_kind, category = _dish_category(dish.get("G"))
                items: list[dict[str, Any]] = []
                for food in _first_list(dish, ("ListeAliments", "listeAliments")):
                    if not isinstance(food, dict):
                        continue
                    name = _label(food.get("L") or food.get("label"), "")
                    if not name:
                        continue
                    items.append(
                        {
                            "name": name,
                            "allergens": _labels_from(
                                food.get("listeAllergenesAlimentaire")
                                or food.get("listeAllergenesAlimentaires")
                                or food.get("ListeAllergenesAlimentaire")
                                or food.get("allergenes"),
                                allergens_ref,
                            ),
                            "quality_labels": _labels_from(
                                food.get("listeLabelsAlimentaires")
                                or food.get("listeLabelsAlimentaire")
                                or food.get("ListeLabelsAlimentaires")
                                or food.get("labels"),
                                labels_ref,
                            ),
                        }
                    )
                if not items:
                    continue
                key = (dish_kind, category)
                existing = dish_index.get(key)
                if existing is not None:
                    existing["items"].extend(items)
                else:
                    group = {"category": category, "items": items}
                    dish_index[key] = group
                    dishes.append(group)

            if dishes:
                meals.append(
                    {
                        "kind": meal_kind,
                        "label": _label(
                            meal.get("L") or meal.get("label"), default_label
                        ),
                        "dishes": dishes,
                    }
                )

        days.append(
            {
                "date": day.isoformat(),
                "weekday": FRENCH_WEEKDAYS[day.weekday()],
                "meals": meals,
            }
        )

    days.sort(key=lambda item: item["date"])
    return {
        "week_start": monday.isoformat(),
        "week_end": (monday + dt.timedelta(days=6)).isoformat(),
        "days": days,
        "source": "PageMenus",
    }


def build_menus_gateway() -> MenusGateway:
    """Cree une passerelle menus avec la connexion Pronote de PretGo."""
    try:
        client = build_client()
    except PronoteNotConfigured as exc:
        raise MenusUnavailable(str(exc) or NOT_CONFIGURED_MESSAGE) from exc
    except PronoteUnavailable as exc:
        raise MenusUnavailable(UNAVAILABLE_MESSAGE) from exc
    return MenusGateway(fetch_week=lambda week: fetch_menu_week(client, week))
