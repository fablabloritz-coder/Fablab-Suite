"""Routes publiques de récupération du mot de passe administrateur PretGo."""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request, session

import database
from fabsuite_core.auth import AdminAuth
import password_reset as reset

bp = Blueprint("password_reset", __name__)

_GENERIC_REQUEST_MESSAGE = (
    "Si un compte administrateur est configuré, un lien de réinitialisation "
    "vient d'être envoyé à l'adresse de référence. Pensez à vérifier les "
    "courriers indésirables."
)


@bp.after_request
def _no_store(response):
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _context(**extra):
    payload = {
        "fallback_command": reset.FALLBACK_COMMAND,
        "local_fallback_command": reset.LOCAL_FALLBACK_COMMAND,
        "min_length": reset.MIN_PASSWORD_LENGTH,
    }
    payload.update(extra)
    return payload


@bp.route("/mot-de-passe-oublie", methods=["GET", "POST"])
def request_reset():
    conn = database.get_db()
    try:
        configured = reset.smtp_configured(conn)
        message = None
        warning = None
        limited = False
        if request.method == "POST":
            ip = reset._client_ip()
            if reset.request_limited(ip):
                limited = True
                message = (
                    "Trop de demandes de réinitialisation. Réessayez dans "
                    "quelques minutes."
                )
            else:
                reset.record_request(ip)
                if configured:
                    token = reset.create_reset_token(conn)
                    sent, _detail = reset.send_reset_email(conn, token)
                    reset._audit(
                        "password_reset_requested" if sent else "password_reset_email_failed"
                    )
                    if not sent:
                        reset.revoke_token(conn, token)
                        warning = (
                            "Le message n'a pas pu être envoyé. La commande de "
                            "secours ci-dessous reste disponible."
                        )
                message = _GENERIC_REQUEST_MESSAGE
        return (
            render_template(
                "password_reset_request.html",
                **_context(
                    configured=configured,
                    message=message,
                    warning=warning,
                    limited=limited,
                ),
            ),
            429 if limited else 200,
        )
    finally:
        conn.close()


@bp.route("/reinitialiser-mot-de-passe/<token>", methods=["GET", "POST"])
def form(token):
    conn = database.get_db()
    try:
        status, row = reset.find_token(conn, token)
        if status != "valid":
            reset._audit("password_reset_token_rejected", reason=status)
            return render_template(
                "password_reset_form.html",
                **_context(invalid=True),
            )

        error = None
        success = False
        limited = False
        if request.method == "POST":
            ip = reset._client_ip()
            if reset.token_limited(ip):
                limited = True
                error = "Trop de tentatives. Réessayez dans quelques minutes."
            else:
                password = request.form.get("new_password", "")
                confirmation = request.form.get("confirm_password", "")
                error = reset.validate_new_password(password, confirmation)
                if error:
                    reset.record_token_failure(ip)
                else:
                    try:
                        # Consommer le jeton avant l'écriture du compte : si
                        # l'écriture échoue, le lien ne peut pas être rejoué.
                        reset.mark_token_used(
                            conn, row["token_hash"], row["username"]
                        )
                        ok, detail = AdminAuth(database.DATA_DIR).reset_password(
                            password
                        )
                    except Exception:
                        current_app.logger.exception(
                            "Réinitialisation du mot de passe admin impossible"
                        )
                        ok, detail = False, "La réinitialisation a échoué."
                    if ok:
                        reset.clear_token_failures(ip)
                        reset._audit("password_reset_success")
                        session.clear()
                        success = True
                    else:
                        reset.record_token_failure(ip)
                        error = detail

        return (
            render_template(
                "password_reset_form.html",
                **_context(
                    token=token,
                    error=error,
                    success=success,
                    limited=limited,
                ),
            ),
            429 if limited else 200,
        )
    finally:
        conn.close()
