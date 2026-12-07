"""PretGo — Blueprint : Tournee du jour."""

from __future__ import annotations

import datetime as dt

from typing import Optional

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
from tournee_service import CACHE_TTL_SECONDS, TourneeUnavailable, get_tournee
from tournee_lib import (
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_SORT_MODE,
    DEFAULT_TOURNEE_MINUTES,
    FALLBACK_SETTING_KEY,
    NO_FALLBACK_LABEL,
    SORT_ETABLISSEMENT,
    SORT_HEURE_SALLE,
    SORT_LABELS,
    SORT_SALLE,
    SORT_URGENCE,
    LayoutError,
    add_room,
    add_zone,
    layout_path,
    layout_preview,
    layout_to_json,
    new_layout,
    normalize_sort_mode,
    normalize_tournee_minutes,
    parse_layout_text,
    read_layout,
    remove_room,
    remove_zone,
    save_layout,
    set_layout_meta,
    sort_payload,
)
from utils import admin_required

bp = Blueprint("tournee", __name__)

DEFAULT_ERROR = "Pronote injoignable, tournée indisponible."
LAYOUT_IMPORT_MAX_BYTES = 256 * 1024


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
):
    """Charge la tournee et applique le tri, sans ecrire en base.

    La page d'affichage et la feuille imprimee partagent exactement cette
    fonction : meme resultat, meme cache et meme repli de tri.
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


@bp.route("/tournee")
@admin_required
def index():
    now = dt.datetime.now()
    raw_date = request.args.get("date", "").strip()
    raw_time = request.args.get("time", "").strip()
    raw_start = request.args.get("debut", "").strip()
    raw_end = request.args.get("fin", "").strip()
    window = _day_window(raw_start, raw_end)
    tournee_minutes = normalize_tournee_minutes(request.args.get("duree"))

    # Une URL canonique fixe la date et l'instant : un rafraichissement du
    # navigateur retombe ainsi sur le meme cache de 5 minutes.
    if not raw_date:
        target = {
            "date": now.date().isoformat(),
            "time": now.time().replace(second=0, microsecond=0).strftime("%H:%M"),
            "duree": tournee_minutes,
            "tri": normalize_sort_mode(request.args.get("tri")),
        }
        if window is not None:
            target["debut"] = window[0].strftime("%H:%M")
            target["fin"] = window[1].strftime("%H:%M")
        return redirect(url_for("tournee.index", **target))

    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))
    day_start, day_end = window if window is not None else (None, None)

    # Le tri est applique apres le cache : changer de mode ou de disposition
    # ne relance aucune requete Pronote.
    requested = normalize_sort_mode(request.args.get("tri"))
    data, error, layout, layout_warning, effective = _load_tournee(
        day, at, requested, day_start, day_end, tournee_minutes
    )
    fallback_place = database.get_setting(FALLBACK_SETTING_KEY, "") or ""

    form_layout = layout or new_layout()
    zones = sorted(
        form_layout.zones.values(),
        key=lambda zone: (zone.ordre, zone.id.casefold()),
    )
    apercu = (
        layout_preview(data.get("stops") or [], layout)
        if data is not None and layout is not None
        else []
    )

    response = make_response(
        render_template(
            "tournee.html",
            data=data,
            error=error,
            day=day,
            at=at,
            day_start=day_start,
            day_end=day_end,
            window_mode=window is not None,
            tournee_minutes=tournee_minutes,
            fallback_place=fallback_place,
            no_fallback_label=NO_FALLBACK_LABEL,
            cache_minutes=CACHE_TTL_SECONDS // 60,
            tri=requested,
            tri_effectif=effective,
            tri_labels=SORT_LABELS,
            tri_par_defaut=(SORT_HEURE_SALLE, SORT_SALLE, SORT_URGENCE),
            layout=layout,
            layout_form=form_layout,
            layout_warning=layout_warning,
            layout_file=str(layout_path()),
            zones=zones,
            regles=form_layout.rules,
            apercu=apercu,
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


@bp.route("/tournee/imprimer")
@admin_required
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
    data, error, _layout, _layout_warning, effective = _load_tournee(
        day, at, requested, day_start, day_end, DEFAULT_TOURNEE_MINUTES
    )

    response = make_response(
        render_template(
            "tournee_impression.html",
            data=data,
            error=error,
            day=day,
            at=at,
            day_start=day_start,
            day_end=day_end,
            full_day=(day_start, day_end) == (DEFAULT_DAY_START, DEFAULT_DAY_END),
            tri=requested,
            tri_effectif=effective,
            tri_labels=SORT_LABELS,
            generated_at=dt.datetime.now(),
        )
    )
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return response


@bp.route("/tournee/etablissement", methods=["POST"])
@admin_required
def etablissement():
    """Ajoute, supprime ou importe la disposition, avec validation."""
    target = _back_to_tournee()
    layout, _warning = read_layout(db_path=database.DATABASE_PATH)
    if layout is None:
        layout = new_layout()

    action = (request.form.get("action") or "").strip()
    message = ""
    try:
        if action == "import":
            layout = _imported_layout()
            message = (
                f"Configuration importée : {len(layout.zones)} zone(s), "
                f"{len(layout.rules)} motif(s)."
            )
        elif action == "add_zone":
            zone_id = (request.form.get("zone_id") or "").strip()
            add_zone(
                layout,
                zone_id,
                request.form.get("zone_nom"),
                request.form.get("zone_ordre"),
            )
            message = f"Zone « {zone_id} » ajoutée."
        elif action == "add_room":
            motif = (request.form.get("motif") or "").strip()
            add_room(layout, motif, request.form.get("zone"))
            message = f"Motif « {motif} » ajouté."
        elif action == "remove_zone":
            zone_id = (request.form.get("zone_id") or "").strip()
            remove_zone(layout, zone_id)
            message = f"Zone « {zone_id} » supprimée."
        elif action == "remove_room":
            remove_room(layout, request.form.get("index"))
            message = "Motif supprimé."
        elif action == "meta":
            set_layout_meta(
                layout,
                request.form.get("etablissement"),
                request.form.get("defaut_nom"),
            )
            message = "Informations enregistrées."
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
            raise LayoutError("Action inconnue.")
        if action != "fallback":
            save_layout(layout, database.DATABASE_PATH)
    except LayoutError as exc:
        flash(str(exc), "danger")
    else:
        if message:
            flash(message, "success")
    return redirect(url_for("tournee.index", **target))


@bp.route("/tournee/etablissement/export")
@admin_required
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
