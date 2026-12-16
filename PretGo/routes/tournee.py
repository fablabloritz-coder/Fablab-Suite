"""PretGo — Blueprint : Tournee du jour."""

from __future__ import annotations

import datetime as dt
import json

from typing import Any, Optional

from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

import database
from pronote_gate import pronote_html_required
from pronote_tournee import RoomListResult, get_pronote_rooms
from tournee_impression import construire_modele
from tournee_service import TourneeUnavailable, get_tournee, refresh_tournee
from tournee_snapshot import read_last_error, read_snapshot
from tournee_lib import (
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_SORT_MODE,
    DEFAULT_TOURNEE_MINUTES,
    DEFAULT_ZONE_NAME,
    FALLBACK_SETTING_KEY,
    MAX_ROOM_FIELD_LENGTH,
    MIGRATION_DECISION_KEY,
    MIGRATION_DECISIONS,
    NO_FALLBACK_LABEL,
    SORT_ETABLISSEMENT,
    SORT_HEURE_SALLE,
    SORT_LABELS,
    SORT_SALLE,
    SORT_URGENCE,
    ZONE_MODE_LABELS,
    ZONE_MODES,
    Layout,
    LayoutError,
    RoomRule,
    Zone,
    add_room,
    add_zone,
    apply_building_proposals,
    catalog_rows,
    layout_path,
    layout_preview,
    layout_to_dict,
    layout_to_json,
    matching_rule,
    merge_room_catalog,
    new_layout,
    normalize_sort_mode,
    normalize_tournee_minutes,
    normalize_zone_mode,
    parse_layout,
    parse_layout_text,
    propose_layout_from_rooms,
    proposed_building,
    read_layout,
    read_room_catalog,
    remove_room,
    remove_zone,
    room_prefix,
    save_layout,
    save_room_catalog,
    set_layout_meta,
    set_room_details,
    sort_payload,
    zone_conflicts,
    zone_for_room,
)
from utils import admin_required

bp = Blueprint("tournee", __name__)

DEFAULT_ERROR = "Pronote injoignable, tournée indisponible."
LAYOUT_IMPORT_MAX_BYTES = 256 * 1024
ROOM_LIST_CACHE_KEY = "tournee_pronote_salles_cache"
ROOM_LIST_CACHE_SECONDS = 3600
ROOM_LIST_ERROR_CACHE_SECONDS = 300


def _pronote_rooms_cached() -> RoomListResult:
    """Liste des salles en cache : une seule session Pronote par heure."""
    raw = database.get_setting(ROOM_LIST_CACHE_KEY, "") or ""
    now = dt.datetime.now()
    if raw:
        try:
            cached = json.loads(raw)
            at = dt.datetime.fromisoformat(str(cached.get("at") or ""))
            ttl = (
                ROOM_LIST_CACHE_SECONDS
                if cached.get("status") == "ok"
                else ROOM_LIST_ERROR_CACHE_SECONDS
            )
            if (now - at).total_seconds() < ttl:
                return RoomListResult(
                    rooms=list(cached.get("rooms") or []),
                    status=str(cached.get("status") or "unavailable"),
                    message=str(cached.get("message") or ""),
                )
        except (ValueError, TypeError):
            pass
    result = get_pronote_rooms()
    try:
        database.set_setting(
            ROOM_LIST_CACHE_KEY,
            json.dumps(
                {
                    "rooms": result.rooms,
                    "status": result.status,
                    "message": result.message,
                    "at": now.isoformat(timespec="seconds"),
                },
                ensure_ascii=False,
            ),
        )
    except Exception:  # noqa: BLE001
        pass
    return result


def _parse_day(raw: str, default: dt.date) -> dt.date:
    try:
        return dt.date.fromisoformat((raw or "").strip())
    except (TypeError, ValueError):
        return default


def _parse_time(raw: str, default: dt.time) -> dt.time:
    try:
        parsed = dt.time.fromisoformat((raw or "").strip())
    except (TypeError, ValueError):
        return default
    return parsed.replace(second=0, microsecond=0)


def _imported_layout():
    """Lit et valide le fichier JSON envoyé par le formulaire d'import."""
    upload = request.files.get("fichier")
    if upload is None or not upload.filename:
        raise LayoutError("Choisissez un fichier JSON à importer.")
    raw = upload.read(LAYOUT_IMPORT_MAX_BYTES + 1)
    if len(raw) > LAYOUT_IMPORT_MAX_BYTES:
        raise LayoutError("Fichier trop volumineux (maximum 256 Ko).")
    if not raw.strip():
        raise LayoutError("Le fichier importé est vide.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise LayoutError(
                "Fichier illisible : encodage UTF-8 attendu."
            ) from exc
    return parse_layout_text(text, origin="import")


def _back_to_tournee() -> dict[str, str]:
    """Garde la date, l'heure et la plage après un POST."""
    target = {"tri": SORT_ETABLISSEMENT}
    raw_date = (request.form.get("date") or "").strip()
    raw_time = (request.form.get("time") or "").strip()
    raw_start = (request.form.get("debut") or "").strip()
    raw_end = (request.form.get("fin") or "").strip()
    raw_duree = (request.form.get("duree") or "").strip()
    if raw_date:
        target["date"] = raw_date
    if raw_time:
        target["time"] = raw_time
    if raw_duree:
        target["duree"] = str(normalize_tournee_minutes(raw_duree))
    if raw_start:
        target["debut"] = raw_start
    if raw_end:
        target["fin"] = raw_end
    return target


def _day_window(
    raw_start: str, raw_end: str
) -> Optional[tuple[dt.time, dt.time]]:
    """Plage explicite (planning imprime), ou ``None`` pour l'heure de depart."""
    if not raw_start and not raw_end:
        return None
    start = _parse_time(raw_start, DEFAULT_DAY_START)
    end = _parse_time(raw_end, DEFAULT_DAY_END)
    if start >= end:
        return None
    return start, end


def _load_tournee(
    day: dt.date,
    at: dt.time,
    requested: str,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    tournee_minutes: int,
    *,
    cache_only: bool = False,
):
    """Charge la tournee et applique le tri, sans ecrire en base.

    La page d'affichage et la feuille imprimee partagent exactement cette
    fonction : meme resultat, meme cache et meme repli de tri. ``cache_only``
    est reserve a la page : elle ne lit que l'instantane, jamais Pronote.
    """
    layout, layout_warning = read_layout(db_path=database.DATABASE_PATH)
    effective = requested
    if requested == SORT_ETABLISSEMENT and layout is None:
        effective = DEFAULT_SORT_MODE
        if not layout_warning:
            layout_warning = (
                "Aucune disposition enregistrée : tri par défaut "
                "(créneau puis salle) utilisé. Ajoutez une zone ci-dessous "
                "pour l'enregistrer dans la base PretGo."
            )

    data = None
    error = None
    try:
        data = get_tournee(
            database.DATABASE_PATH,
            day,
            at,
            day_start=day_start,
            day_end=day_end,
            tournee_minutes=tournee_minutes,
            cache_only=cache_only,
        )
    except TourneeUnavailable as exc:
        error = str(exc) or DEFAULT_ERROR
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "Tournee indisponible (%s).", type(exc).__name__
        )
        error = DEFAULT_ERROR

    if data is not None:
        data = sort_payload(data, effective, layout)
    return data, error, layout, layout_warning, effective


def _snapshot_view(snapshot: Optional[dict]) -> Optional[dict]:
    """Horodatage lisible de l'instantane affiche."""
    if not snapshot:
        return None
    request_info = snapshot.get("request") or {}
    fetched_label = ""
    try:
        fetched = dt.datetime.fromisoformat(str(snapshot.get("fetched_at") or ""))
        fetched_label = fetched.strftime("%d/%m/%Y à %H:%M")
    except (TypeError, ValueError):
        fetched_label = str(snapshot.get("fetched_at") or "")
    date_label = ""
    try:
        date_label = dt.date.fromisoformat(
            str(request_info.get("date") or "")
        ).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        date_label = str(request_info.get("date") or "")
    return {
        "fetched_at": str(snapshot.get("fetched_at") or ""),
        "fetched_at_label": fetched_label,
        "date_label": date_label,
        "at": str(request_info.get("time") or ""),
        "duree": request_info.get("duree"),
    }


def _request_matches(
    payload: Optional[dict],
    day: dt.date,
    at: dt.time,
    day_start: Optional[dt.time],
    day_end: Optional[dt.time],
    tournee_minutes: int,
) -> bool:
    """Vrai si l'erreur enregistrée vise exactement ce contexte."""
    if not payload:
        return False
    try:
        stored_minutes = int(payload.get("duree"))
    except (TypeError, ValueError):
        stored_minutes = DEFAULT_TOURNEE_MINUTES
    return (
        str(payload.get("date") or "") == day.isoformat()
        and str(payload.get("time") or "") == at.strftime("%H:%M")
        and str(payload.get("debut") or "")
        == (day_start.strftime("%H:%M") if day_start else "")
        and str(payload.get("fin") or "")
        == (day_end.strftime("%H:%M") if day_end else "")
        and stored_minutes == int(tournee_minutes)
    )


def _request_target(payload: dict, tri: str) -> dict:
    """Paramètres d'URL qui décrivent ce contexte enregistré."""
    target = {
        "date": str(payload.get("date") or ""),
        "time": str(payload.get("time") or ""),
        "duree": normalize_tournee_minutes(payload.get("duree")),
        "tri": tri,
    }
    if str(payload.get("debut") or ""):
        target["debut"] = str(payload.get("debut"))
    if str(payload.get("fin") or ""):
        target["fin"] = str(payload.get("fin"))
    return target


def _context_from_request(payload: dict) -> tuple:
    """Date, heure, plage et durée d'un contexte enregistré."""
    now = dt.datetime.now()
    day = _parse_day(str(payload.get("date") or ""), now.date())
    at = _parse_time(
        str(payload.get("time") or ""),
        now.time().replace(second=0, microsecond=0),
    )
    window = _day_window(
        str(payload.get("debut") or ""), str(payload.get("fin") or "")
    )
    day_start, day_end = window if window is not None else (None, None)
    minutes = normalize_tournee_minutes(payload.get("duree"))
    return day, at, day_start, day_end, minutes


@bp.route("/tournee")
@admin_required
@pronote_html_required('core.index')
def index():
    now = dt.datetime.now()
    raw_date = request.args.get("date", "").strip()
    raw_time = request.args.get("time", "").strip()
    raw_start = request.args.get("debut", "").strip()
    raw_end = request.args.get("fin", "").strip()
    query_window = _day_window(raw_start, raw_end)
    query_minutes = normalize_tournee_minutes(request.args.get("duree"))
    requested = normalize_sort_mode(request.args.get("tri"))
    snapshot = read_snapshot()
    last_error = read_last_error()
    snapshot_request = snapshot.get("request") if snapshot else None
    error_request = last_error.get("request") if last_error else None

    # Une URL canonique fixe le contexte : au chargement, celui des dernieres
    # donnees en base, sinon l'instant courant. Aucun appel Pronote.
    if not raw_date:
        if snapshot_request:
            target = _request_target(snapshot_request, requested)
        else:
            target = {
                "date": now.date().isoformat(),
                "time": now.time()
                .replace(second=0, microsecond=0)
                .strftime("%H:%M"),
                "duree": query_minutes,
                "tri": requested,
            }
            if query_window is not None:
                target["debut"] = query_window[0].strftime("%H:%M")
                target["fin"] = query_window[1].strftime("%H:%M")
        return redirect(url_for("tournee.index", **target))

    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))
    day_start, day_end = (
        query_window if query_window is not None else (None, None)
    )
    tournee_minutes = query_minutes
    error_visible = _request_matches(
        error_request, day, at, day_start, day_end, tournee_minutes
    )

    # Sans erreur pour ce contexte, l'en-tete et le formulaire decrivent les
    # dernieres donnees en base, pas une date demandee sans effet.
    if not error_visible and snapshot_request:
        (
            day,
            at,
            day_start,
            day_end,
            tournee_minutes,
        ) = _context_from_request(snapshot_request)

    # La page ne lit que le dernier instantane en base : aucun appel Pronote
    # au chargement ou au rechargement de l'onglet. Le tri reste local.
    data, error, layout, layout_warning, effective = _load_tournee(
        day,
        at,
        requested,
        day_start,
        day_end,
        tournee_minutes,
        cache_only=True,
    )
    if error_visible and last_error:
        error = str(last_error.get("message") or "") or error
    error_kind = "base" if error and (
        "Base PretGo" in error
        or "base PretGo" in error
        or "enregistrer dans la base" in error
    ) else "pronote"
    fallback_place = database.get_setting(FALLBACK_SETTING_KEY, "") or ""

    apercu = (
        layout_preview(data.get("stops") or [], layout)
        if data is not None and layout is not None
        else []
    )
    layout_zones = (
        sorted(
            layout.zones.values(),
            key=lambda zone: (zone.ordre, zone.id.casefold()),
        )
        if layout is not None
        else []
    )

    response = make_response(
        render_template(
            "tournee.html",
            data=data,
            error=error,
            error_kind=error_kind,
            snapshot=_snapshot_view(snapshot),
            day=day,
            at=at,
            day_start=day_start,
            day_end=day_end,
            window_mode=day_start is not None,
            tournee_minutes=tournee_minutes,
            fallback_place=fallback_place,
            no_fallback_label=NO_FALLBACK_LABEL,
            tri=requested,
            tri_effectif=effective,
            tri_labels=SORT_LABELS,
            tri_par_defaut=(SORT_HEURE_SALLE, SORT_SALLE, SORT_URGENCE),
            layout=layout,
            layout_warning=layout_warning,
            layout_file=str(layout_path()),
            layout_zones=layout_zones,
            layout_room_count=len(layout.rules) if layout is not None else 0,
            layout_default_name=(
                layout.default_name if layout is not None else DEFAULT_ZONE_NAME
            ),
            apercu=apercu,
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


@bp.route("/tournee/rafraichir", methods=["POST"])
@admin_required
@pronote_html_required('core.index')
def rafraichir():
    """Interroge Pronote, remplace l'instantane, puis revient sur la page."""
    now = dt.datetime.now()
    raw_date = (request.form.get("date") or "").strip()
    raw_time = (request.form.get("time") or "").strip()
    raw_start = (request.form.get("debut") or "").strip()
    raw_end = (request.form.get("fin") or "").strip()
    # Deux raccourcis de la page declenchent aussi une vraie requete :
    # revenir a maintenant, et reprendre la tournee apres la pause.
    if request.form.get("maintenant"):
        raw_date = now.date().isoformat()
        raw_time = now.time().replace(second=0, microsecond=0).strftime("%H:%M")
        raw_start = raw_end = ""
    elif request.form.get("reprendre"):
        raw_time = (request.form.get("reprendre") or "").strip()
        raw_start = raw_end = ""
    day = _parse_day(raw_date, now.date())
    at = _parse_time(
        raw_time, now.time().replace(second=0, microsecond=0)
    )
    window = _day_window(raw_start, raw_end)
    day_start, day_end = window if window is not None else (None, None)
    tournee_minutes = normalize_tournee_minutes(request.form.get("duree"))
    requested = normalize_sort_mode(request.form.get("tri"))

    try:
        refresh_tournee(
            database.DATABASE_PATH,
            day,
            at,
            day_start=day_start,
            day_end=day_end,
            tournee_minutes=tournee_minutes,
        )
    except TourneeUnavailable:
        # Le message est deja conserve en base et sera affiche au GET.
        pass
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "Rafraichissement de la tournee impossible (%s).",
            type(exc).__name__,
        )

    target = {
        "date": day.isoformat(),
        "time": at.strftime("%H:%M"),
        "duree": tournee_minutes,
        "tri": requested,
    }
    if window is not None:
        target["debut"] = day_start.strftime("%H:%M")
        target["fin"] = day_end.strftime("%H:%M")
    return redirect(url_for("tournee.index", **target), code=303)


@bp.route("/tournee/imprimer")
@admin_required
@pronote_html_required('core.index')
def imprimer():
    """Feuille papier de la meme tournee que /tournee, en lecture seule."""
    now = dt.datetime.now()
    raw_date = request.args.get("date", "").strip()
    raw_time = request.args.get("time", "").strip()
    # La feuille imprimee est un planning du jour : la journee complete est
    # son defaut. Une plage explicite reste possible pour les appelants.
    window = _day_window(
        request.args.get("debut", "").strip(),
        request.args.get("fin", "").strip(),
    ) or (DEFAULT_DAY_START, DEFAULT_DAY_END)
    day_start, day_end = window
    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))
    requested = normalize_sort_mode(request.args.get("tri"))
    data, error, layout, _layout_warning, effective = _load_tournee(
        day, at, requested, day_start, day_end, DEFAULT_TOURNEE_MINUTES
    )
    full_day = (day_start, day_end) == (DEFAULT_DAY_START, DEFAULT_DAY_END)
    # La feuille papier est construite hors gabarit : sections par zone,
    # pagination A4 et numerotation sont testables sans navigateur.
    modele = construire_modele(
        data,
        layout,
        day=day,
        day_start=day_start,
        day_end=day_end,
        full_day=full_day,
        generated_at=dt.datetime.now(),
        tri_label=SORT_LABELS.get(effective, effective),
    )

    response = make_response(
        render_template(
            "tournee_impression.html",
            modele=modele,
            data=data,
            error=error,
            day=day,
            at=at,
            day_start=day_start,
            day_end=day_end,
            full_day=full_day,
            tri=requested,
            tri_effectif=effective,
            tri_labels=SORT_LABELS,
            generated_at=modele["genere_le"],
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


def _config_target() -> dict[str, str]:
    """Garde la date et l'heure en revenant sur la page de configuration."""
    target: dict[str, str] = {}
    raw_date = (request.form.get("date") or "").strip()
    raw_time = (request.form.get("time") or "").strip()
    if raw_date:
        target["date"] = raw_date
    if raw_time:
        target["time"] = raw_time
    return target


def _form_rooms(field: str = "salles_vues") -> list[str]:
    """Liste blanche des salles lues, envoyée par la page de configuration."""
    raw = request.form.get(field) or "[]"
    try:
        values = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(values, list):
        return []
    rooms: list[str] = []
    for value in values:
        name = " ".join(str(value or "").split())
        if name and len(name) <= 60 and name not in rooms:
            rooms.append(name)
    return rooms


def _migration_counts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Résumé lisible des préfills de bâtiment proposés, jamais appliqués."""
    counts: dict[str, list[str]] = {}
    for row in rows:
        if row["batiment"] or not row["propose_batiment"]:
            continue
        counts.setdefault(row["propose_batiment"], []).append(row["nom"])
    return [
        {
            "batiment": name,
            "nombre": len(names),
            "exemples": ", ".join(names[:4]),
        }
        for name, names in sorted(counts.items(), key=lambda item: item[0].casefold())
    ]


def _config_context(day: dt.date, at: dt.time) -> dict[str, Any]:
    """Charge l'écran sans écrire : Pronote peut être indisponible."""
    layout, warning = read_layout(db_path=database.DATABASE_PATH)
    catalog = read_room_catalog(database.DATABASE_PATH)
    data = None
    error = ""
    try:
        data = get_tournee(
            database.DATABASE_PATH,
            day,
            at,
            tournee_minutes=DEFAULT_TOURNEE_MINUTES,
        )
    except TourneeUnavailable as exc:
        error = str(exc) or DEFAULT_ERROR
    except Exception as exc:  # noqa: BLE001
        current_app.logger.warning(
            "Salles indisponibles (%s).", type(exc).__name__
        )
        error = DEFAULT_ERROR
    rooms_seen = list((data or {}).get("rooms_seen") or [])
    merged = merge_room_catalog(catalog, rooms_seen, today=day)

    # Liste complète des salles configurees dans Pronote, en lecture seule.
    if data is not None:
        try:
            room_list = _pronote_rooms_cached()
        except Exception:  # noqa: BLE001
            room_list = RoomListResult()
    else:
        room_list = RoomListResult(
            status="unavailable",
            message=(
                "Pronote est injoignable : la liste complète des salles ne "
                "peut pas être lue. Les salles déjà vues restent affichées."
            ),
        )
    pronote_keys = {name.casefold() for name in room_list.rooms}
    for name in room_list.rooms:
        key = name.casefold()
        if key in merged:
            continue
        merged[key] = {
            "nom": name,
            "premiere_vue": "",
            "derniere_vue": "",
        }

    # Les salles déjà enregistrées mais jamais cataloguées restent visibles.
    if layout is not None:
        for rule in layout.rules:
            if "*" in rule.motif:
                continue
            name = rule.motif
            if any(
                item.get("nom", "").casefold() == name.casefold()
                for item in merged.values()
            ):
                continue
            merged[name.casefold()] = {
                "nom": name,
                "premiere_vue": "",
                "derniere_vue": "",
            }

    rows: list[dict[str, Any]] = []
    for item in catalog_rows(merged, today=day):
        name = str(item["nom"])
        rule = matching_rule(name, layout)
        zone = zone_for_room(name, layout)
        declared = rule if rule is not None and "*" not in rule.motif else None
        batiment = declared.batiment if declared is not None else ""
        rows.append(
            {
                **item,
                "zone_id": zone.id if zone is not None else "",
                "zone_nom": zone.nom if zone is not None else "",
                "ordre": declared.ordre if declared is not None else None,
                "batiment": batiment,
                "etage": declared.etage if declared is not None else "",
                "numero": declared.numero if declared is not None else "",
                "propose_batiment": (
                    "" if batiment else proposed_building(name)
                ),
                "prefixe": room_prefix(name),
                "vu_pronote": name in rooms_seen,
                "connue_pronote": name.casefold() in pronote_keys,
            }
        )

    def _declared_key(value: str) -> tuple[Any, ...]:
        text = str(value or "").strip()
        if text.isdigit():
            return (0, int(text), "")
        if text:
            return (1, 0, text.casefold())
        return (2, 0, "")

    rows.sort(
        key=lambda row: (
            row["zone_nom"].casefold(),
            row["batiment"].casefold() or "~",
            _declared_key(row["etage"]),
            _declared_key(row["numero"]),
            row["nom"].casefold(),
        )
    )
    zones = (
        sorted(
            layout.zones.values(),
            key=lambda zone: (zone.ordre, zone.id.casefold()),
        )
        if layout is not None
        else []
    )
    proposed = propose_layout_from_rooms(
        [row["nom"] for row in rows if not row["ancienne"]],
        etablissement=(layout.etablissement if layout is not None else ""),
    )
    return {
        "layout": layout,
        "layout_warning": warning,
        "layout_form": layout or new_layout(),
        "zones": zones,
        "rooms": rows,
        "rooms_active": [row for row in rows if not row["ancienne"]],
        "rooms_old": [row for row in rows if row["ancienne"]],
        "default_zone_id": (
            layout.default_zone if layout is not None else propose_layout_from_rooms([]).default_zone
        ),
        "default_name": (
            layout.default_name if layout is not None else DEFAULT_ZONE_NAME
        ),
        "proposed": proposed,
        "proposed_json": layout_to_dict(proposed),
        "show_proposal": bool(proposed.rules)
        and (layout is None or not layout.rules),
            "rooms_seen": rooms_seen,
        "pronote_rooms_status": room_list.status,
        "pronote_rooms_message": room_list.message,
        "pronote_rooms_count": len(room_list.rooms),
        "rooms_total": len(rows),
        "buildings": sorted(
            {
                value
                for value in (
                    [row["batiment"] for row in rows]
                    + [row["propose_batiment"] for row in rows]
                )
                if value
            },
            key=str.casefold,
        ),
        "floors": sorted(
            {row["etage"] for row in rows if row["etage"]},
            key=lambda value: (not value.isdigit(), int(value) if value.isdigit() else value),
        ),
        "migration_proposals": [
            row
            for row in rows
            if not row["batiment"] and row["propose_batiment"]
        ],
        "migration_counts": _migration_counts(rows),
        "show_migration": bool(
            (database.get_setting(MIGRATION_DECISION_KEY, "") or "")
            not in MIGRATION_DECISIONS
            and any(
                not row["batiment"] and row["propose_batiment"] for row in rows
            )
        ),
        "room_field_max": MAX_ROOM_FIELD_LENGTH,
        "rooms_seen_json": json.dumps(rooms_seen, ensure_ascii=False),
        "rooms_active_json": json.dumps(
            [row["nom"] for row in rows if not row["ancienne"]],
            ensure_ascii=False,
        ),
        "data": data,
        "error": error,
        "mode_labels": ZONE_MODE_LABELS,
        "zone_modes": ZONE_MODES,
        "fallback_place": database.get_setting(FALLBACK_SETTING_KEY, "") or "",
        "no_fallback_label": NO_FALLBACK_LABEL,
    }


@bp.route("/tournee/etablissement", methods=["GET"])
@admin_required
@pronote_html_required('core.index')
def etablissement_page():
    """Écran lisible pour classer les salles et régler l'ordre de passage."""
    now = dt.datetime.now()
    day = _parse_day(request.args.get("date", ""), now.date())
    at = _parse_time(
        request.args.get("time", ""),
        now.time().replace(second=0, microsecond=0),
    )
    context = _config_context(day, at)
    response = make_response(
        render_template(
            "tournee_etablissement.html",
            day=day,
            at=at,
            **context,
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


def _posted_zones() -> dict[str, Zone]:
    ids = request.form.getlist("zone_id")
    names = request.form.getlist("zone_nom")
    modes = request.form.getlist("zone_mode")
    zones: dict[str, Zone] = {}
    for index, raw_id in enumerate(ids):
        zone_id = " ".join(str(raw_id or "").split())
        if not zone_id:
            continue
        key = zone_id.casefold()
        if key in zones:
            raise LayoutError(
                f"La zone « {zone_id} » apparaît deux fois. "
                "Renommez ou retirez l'une des deux, puis enregistrez."
            )
        name = " ".join(
            str(names[index] if index < len(names) else "").split()
        ) or zone_id
        if len(name) > 120:
            raise LayoutError(
                f"Le nom de la zone « {name[:40]}… » dépasse 120 caractères. "
                "Raccourcissez-le, puis enregistrez."
            )
        mode = normalize_zone_mode(modes[index] if index < len(modes) else "")
        zones[key] = Zone(
            id=zone_id,
            nom=name,
            ordre=(index + 1) * 10,
            mode=mode,
        )
    return zones


def _posted_room_field(
    values: list[str], index: int, label: str, name: str
) -> str:
    raw = values[index] if index < len(values) else ""
    text = " ".join(str(raw or "").split())
    if len(text) > MAX_ROOM_FIELD_LENGTH:
        raise LayoutError(
            f"Le champ {label} de la salle « {name} » est limité à "
            f"{MAX_ROOM_FIELD_LENGTH} caractères."
        )
    return text


def _posted_rules(layout: Layout) -> list[RoomRule]:
    names = request.form.getlist("salle_nom")
    zones = request.form.getlist("salle_zone")
    orders = request.form.getlist("salle_ordre")
    buildings = request.form.getlist("salle_batiment")
    floors = request.form.getlist("salle_etage")
    numbers = request.form.getlist("salle_numero")
    if len(names) > 1500:
        raise LayoutError(
            "Trop de salles d'un coup (1500 maximum). "
            "Retirez les salles inutiles, puis réessayez."
        )
    rules: list[RoomRule] = []
    seen: set[str] = set()
    for index, raw_name in enumerate(names):
        name = " ".join(str(raw_name or "").split())
        if not name:
            continue
        if "*" in name or len(name) > 60:
            raise LayoutError(
                f"Le nom de salle « {name[:40]} » n'est pas valide. "
                "Utilisez le nom exact affiché par Pronote, sans astérisque."
            )
        key = name.casefold()
        if key in seen:
            raise LayoutError(
                f"La salle « {name} » apparaît deux fois. "
                "Retirez la ligne en trop, puis enregistrez."
            )
        seen.add(key)
        zone_id = " ".join(
            str(zones[index] if index < len(zones) else "").split()
        )
        if zone_id.casefold() not in layout.zones and zone_id.casefold() != layout.default_zone.casefold():
            raise LayoutError(
                f"La salle « {name} » est rattachée à une zone qui n'existe plus. "
                f"Choisissez « {layout.default_name} » ou une autre zone, "
                "puis enregistrez."
            )
        order = None
        raw_order = orders[index] if index < len(orders) else ""
        if str(raw_order).strip():
            try:
                order = int(raw_order)
            except (TypeError, ValueError) as exc:
                raise LayoutError(
                    f"L'ordre manuel de la salle « {name} » doit être un nombre."
                ) from exc
            if order < 0:
                raise LayoutError(
                    f"L'ordre manuel de la salle « {name} » doit être positif."
                )
        rules.append(
            RoomRule(
                motif=name,
                zone=zone_id,
                ordre=order,
                batiment=_posted_room_field(buildings, index, "bâtiment", name),
                etage=_posted_room_field(floors, index, "étage", name),
                numero=_posted_room_field(numbers, index, "numéro", name),
            )
        )

    # Les anciennes règles larges (L1*) restent valables : l'écran ne les
    # affiche pas, mais les effacer changerait silencieusement des salles.
    for rule in layout.rules:
        if "*" not in rule.motif or rule.motif.casefold() in seen:
            continue
        zone_id = rule.zone
        if (
            zone_id.casefold() not in layout.zones
            and zone_id.casefold() != layout.default_zone.casefold()
        ):
            zone_id = layout.default_zone
        rules.append(
            RoomRule(
                motif=rule.motif,
                zone=zone_id,
                ordre=rule.ordre,
                batiment=rule.batiment,
                etage=rule.etage,
                numero=rule.numero,
            )
        )
    return rules


def _save_catalog(rooms_seen: list[str]) -> str:
    """Met à jour l'historique des salles ; renvoie un avertissement lisible."""
    try:
        catalog = read_room_catalog(database.DATABASE_PATH)
        merged = merge_room_catalog(catalog, rooms_seen)
        save_room_catalog(merged, database.DATABASE_PATH)
    except LayoutError as exc:
        return (
            "La configuration est enregistrée, mais l'historique des salles "
            f"n'a pas pu l'être : {exc}"
        )
    return ""


@bp.route("/tournee/etablissement", methods=["POST"])
@admin_required
@pronote_html_required('core.index')
def etablissement():
    """Enregistre les choix de l'écran, avec validation et message clair."""
    target = _config_target()
    layout, _warning = read_layout(db_path=database.DATABASE_PATH)
    if layout is None:
        layout = new_layout()

    action = (request.form.get("action") or "").strip()
    message = ""
    warning = ""
    remove_name = " ".join((request.form.get("retirer_salle") or "").split())
    if remove_name:
        try:
            matching = [
                index
                for index, rule in enumerate(layout.rules)
                if "*" not in rule.motif
                and rule.motif.casefold() == remove_name.casefold()
            ]
            catalog = read_room_catalog(database.DATABASE_PATH)
            catalog_keys = [
                key
                for key, item in catalog.items()
                if str(item.get("nom", "")).casefold() == remove_name.casefold()
            ]
            if not matching and not catalog_keys:
                raise LayoutError(
                    f"La salle « {remove_name} » n'est plus dans l'ordre. "
                    "Rechargez la page, puis réessayez."
                )
            for index in reversed(matching):
                remove_room(layout, index)
            for key in catalog_keys:
                del catalog[key]
            save_layout(layout, database.DATABASE_PATH)
            save_room_catalog(catalog, database.DATABASE_PATH)
        except LayoutError as exc:
            flash(str(exc), "danger")
        else:
            flash(
                f"Salle « {remove_name} » retirée. "
                "Elle réapparaîtra si Pronote la mentionne à nouveau.",
                "success",
            )
        return redirect(url_for("tournee.etablissement_page", **target))
    try:
        if action == "import":
            layout = _imported_layout()
            message = (
                f"Configuration importée : {len(layout.zones)} zone(s), "
                f"{len(layout.rules)} salle(s)."
            )
        elif action == "save_config":
            zones = _posted_zones()
            candidate = Layout(
                etablissement=" ".join(
                    (request.form.get("etablissement") or "").split()
                ),
                zones=zones,
                default_zone=layout.default_zone,
                default_name=" ".join(
                    (request.form.get("defaut_nom") or "").split()
                )
                or DEFAULT_ZONE_NAME,
                origin="page de configuration",
            )
            if len(candidate.etablissement) > 120:
                raise LayoutError(
                    "Le nom de l'établissement est limité à 120 caractères."
                )
            if len(candidate.default_name) > 120:
                raise LayoutError(
                    "Le nom des cas particuliers est limité à 120 caractères."
                )
            candidate.rules = _posted_rules(candidate)
            parse_layout(layout_to_dict(candidate))
            layout = candidate
            message = (
                f"Ordre de passage enregistré : {len(zones)} zone(s), "
                f"{len(candidate.rules)} salle(s)."
            )
        elif action == "auto_zones":
            rooms = _form_rooms("salles_disponibles")
            if not rooms:
                raise LayoutError(
                    "Aucune salle n'a été lue pour le moment. "
                    "Vérifiez la connexion Pronote, cliquez sur Réessayer, "
                    "ou ajoutez une salle à la main plus bas."
                )
            layout = propose_layout_from_rooms(rooms)
            if not layout.rules:
                raise LayoutError(
                    "Aucune salle exploitable n'a été trouvée. "
                    "Ajoutez une salle à la main, puis enregistrez."
                )
            message = (
                f"Zones proposées créées : {len(layout.zones)} zone(s). "
                "Renommez-les et vérifiez l'ordre avant de terminer."
            )
        elif action == "add_zone":
            zone_id = (request.form.get("zone_id") or "").strip()
            add_zone(
                layout,
                zone_id,
                request.form.get("zone_nom"),
                request.form.get("zone_ordre"),
                request.form.get("zone_mode"),
            )
            message = f"Zone « {zone_id} » ajoutée."
        elif action == "add_room":
            room = (request.form.get("motif") or "").strip()
            add_room(layout, room, request.form.get("zone"))
            zone = layout.zones.get((request.form.get("zone") or "").casefold())
            where = zone.nom if zone is not None else layout.default_name
            message = f"Salle « {room} » ajoutée dans « {where} »."
        elif action == "delete_zone":
            zone_id = (request.form.get("zone_id") or "").strip()
            key = zone_id.casefold()
            zone = layout.zones.get(key)
            if zone is None:
                raise LayoutError(f"La zone « {zone_id} » n'existe plus.")
            moved = 0
            for rule in layout.rules:
                if rule.zone.casefold() == key:
                    rule.zone = layout.default_zone
                    moved += 1
            del layout.zones[key]
            message = (
                f"Zone « {zone.nom} » retirée. "
                f"{moved} salle(s) passent dans « {layout.default_name} »."
            )
        elif action == "remove_zone":
            zone_id = (request.form.get("zone_id") or "").strip()
            remove_zone(layout, zone_id)
            message = f"Zone « {zone_id} » supprimée."
        elif action == "remove_room":
            remove_room(layout, request.form.get("index"))
            message = "Salle retirée de l'ordre."
        elif action == "meta":
            set_layout_meta(
                layout,
                request.form.get("etablissement"),
                request.form.get("defaut_nom"),
            )
            message = "Informations enregistrées."
        elif action == "bulk_apply":
            rooms = _form_rooms("salles")
            if not rooms:
                raise LayoutError(
                    "Cochez au moins une salle dans la liste, puis appliquez."
                )
            if len(rooms) > 1500:
                raise LayoutError(
                    "Trop de salles d'un coup (1500 maximum). "
                    "Affinez le filtre, puis réessayez."
                )
            zone_id = " ".join((request.form.get("bulk_zone") or "").split())
            batiment = " ".join((request.form.get("bulk_batiment") or "").split())
            etage = " ".join((request.form.get("bulk_etage") or "").split())
            confirmer = (request.form.get("confirmer") or "") == "1"
            if not (zone_id or batiment or etage):
                raise LayoutError(
                    "Choisissez une zone, un bâtiment ou un étage à appliquer "
                    "aux salles cochées."
                )
            for label, value in (
                ("bâtiment", batiment),
                ("étage", etage),
            ):
                if len(value) > MAX_ROOM_FIELD_LENGTH:
                    raise LayoutError(
                        f"Le champ {label} est limité à "
                        f"{MAX_ROOM_FIELD_LENGTH} caractères."
                    )
            if zone_id:
                key = zone_id.casefold()
                if (
                    key not in layout.zones
                    and key != layout.default_zone.casefold()
                ):
                    raise LayoutError(
                        "La zone choisie n'existe plus. Rechargez la page, "
                        "puis réessayez."
                    )
                conflicts = zone_conflicts(layout, rooms, zone_id)
                if conflicts and not confirmer:
                    names = ", ".join(
                        f"{item['salle']} ({item['zone']})"
                        for item in conflicts[:5]
                    )
                    suite = (
                        f" et {len(conflicts) - 5} autre(s)"
                        if len(conflicts) > 5
                        else ""
                    )
                    raise LayoutError(
                        f"{len(conflicts)} salle(s) sont déjà dans une autre "
                        f"zone : {names}{suite}. Rien n'a été appliqué. "
                        "Cochez « Réaffecter les salles déjà classées », "
                        "puis validez à nouveau."
                    )
            for name in rooms:
                set_room_details(
                    layout,
                    name,
                    zone=zone_id or None,
                    batiment=batiment if batiment else None,
                    etage=etage if etage else None,
                )
            details = [
                label
                for label, value in (
                    ("zone", zone_id),
                    ("bâtiment", batiment),
                    ("étage", etage),
                )
                if value
            ]
            message = (
                f"{len(rooms)} salle(s) mises à jour : "
                + ", ".join(details)
                + "."
            )
        elif action == "apply_migration":
            rooms: list[str] = []
            try:
                rooms.extend(_pronote_rooms_cached().rooms)
            except Exception:  # noqa: BLE001
                pass
            try:
                rooms.extend(
                    str(item.get("nom") or "")
                    for item in read_room_catalog(
                        database.DATABASE_PATH
                    ).values()
                )
            except LayoutError:
                pass
            applied = apply_building_proposals(layout, rooms)
            database.set_setting(MIGRATION_DECISION_KEY, "applied")
            message = (
                f"{applied} salle(s) préremplies avec un bâtiment proposé. "
                "Vérifiez et corrigez au besoin, puis enregistrez."
                if applied
                else "Aucune salle ne pouvait être préremplie."
            )
        elif action == "ignore_migration":
            database.set_setting(MIGRATION_DECISION_KEY, "ignored")
            message = (
                "Proposition de préremplissage ignorée : aucun bâtiment "
                "n'a été ajouté. Vous pouvez les saisir à la main."
            )
        elif action == "fallback":
            place = " ".join((request.form.get("lieu_repli") or "").split())
            if len(place) > 80:
                raise LayoutError(
                    "Le lieu de repli est limité à 80 caractères."
                )
            database.set_setting(FALLBACK_SETTING_KEY, place)
            message = (
                f"Lieu de repli enregistré : {place}."
                if place
                else "Lieu de repli effacé : la fiche personnel affichera « Sans salle »."
            )
        else:
            raise LayoutError(
                "Cette action n'est pas reconnue. Rechargez la page, "
                "puis utilisez les boutons affichés."
            )
        if action != "fallback":
            save_layout(layout, database.DATABASE_PATH)
            if action in (
                "save_config",
                "auto_zones",
                "add_room",
                "bulk_apply",
            ):
                warning = _save_catalog(_form_rooms())
    except LayoutError as exc:
        flash(str(exc), "danger")
    else:
        if message:
            flash(message, "success")
        if warning:
            flash(warning, "warning")
    return redirect(url_for("tournee.etablissement_page", **target))


@bp.route("/tournee/etablissement/export")
@admin_required
@pronote_html_required('core.index')
def etablissement_export():
    """Télécharge le JSON standard de la disposition effective."""
    layout, _warning = read_layout(db_path=database.DATABASE_PATH)
    response = make_response(layout_to_json(layout or new_layout()))
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Content-Disposition"] = (
        'attachment; filename="etablissement.json"'
    )
    response.headers["Cache-Control"] = "no-store, private"
    return response
