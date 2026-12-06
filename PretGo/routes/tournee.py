"""PretGo — Blueprint : Tournee du jour."""

from __future__ import annotations

import datetime as dt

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
    DEFAULT_SORT_MODE,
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
    """Garde la date, l'heure et le mode établissement après un POST."""
    target = {"tri": SORT_ETABLISSEMENT}
    raw_date = (request.form.get("date") or "").strip()
    raw_time = (request.form.get("time") or "").strip()
    if raw_date:
        target["date"] = raw_date
    if raw_time:
        target["time"] = raw_time
    return target


def _load_tournee(day: dt.date, at: dt.time, requested: str):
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
        data = get_tournee(database.DATABASE_PATH, day, at)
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

    # Une URL canonique fixe la date et l'heure : un rafraichissement du
    # navigateur retombe ainsi sur le meme cache de 5 minutes.
    if not raw_date or not raw_time:
        return redirect(
            url_for(
                "tournee.index",
                date=raw_date or now.date().isoformat(),
                time=raw_time or now.strftime("%H:%M"),
                tri=normalize_sort_mode(request.args.get("tri")),
            )
        )

    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))

    # Le tri est applique apres le cache : changer de mode ou de disposition
    # ne relance aucune requete Pronote.
    requested = normalize_sort_mode(request.args.get("tri"))
    data, error, layout, layout_warning, effective = _load_tournee(
        day, at, requested
    )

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
    day = _parse_day(raw_date, now.date())
    at = _parse_time(raw_time, now.time().replace(second=0, microsecond=0))
    requested = normalize_sort_mode(request.args.get("tri"))
    data, error, _layout, _layout_warning, effective = _load_tournee(
        day, at, requested
    )

    response = make_response(
        render_template(
            "tournee_impression.html",
            data=data,
            error=error,
            day=day,
            at=at,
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
        else:
            raise LayoutError("Action inconnue.")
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
