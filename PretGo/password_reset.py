"""Récupération du mot de passe admin de PretGo par email.

Le jeton n'est jamais stocké en clair : la base ne contient que son empreinte
SHA-256, liée au compte ``admin`` et à une date d'expiration courte. Un jeton
est invalidé dès qu'il est utilisé ou qu'un nouveau est demandé.

La voie email est optionnelle. Si le SMTP n'est pas configuré, l'application
renvoie vers la commande de secours locale (``fabsuite-ubuntu.sh
reset-password`` ou ``suite_admin.py``) qui agit directement sur
``admin_auth.json``.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import smtplib
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from flask import current_app, has_request_context, request, url_for

from database import get_setting
from fabsuite_core.auth import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    MIN_PASSWORD_LENGTH,
)

TOKEN_TTL_MINUTES = 15
REQUEST_MAX_ATTEMPTS = 3
REQUEST_WINDOW_SECONDS = 15 * 60
TOKEN_MAX_FAILURES = 5
TOKEN_FAILURE_WINDOW_SECONDS = 15 * 60

FALLBACK_COMMAND = "./fabsuite-ubuntu.sh reset-password --confirm"
LOCAL_FALLBACK_COMMAND = (
    "python3 suite_admin.py auth reset --app pretgo "
    "--data-dir PretGo/data --yes --generate"
)

_REQUEST_ATTEMPTS = {}
_TOKEN_FAILURES = {}
_ATTEMPTS_LOCK = threading.Lock()


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(value):
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso(value):
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _hash_token(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _client_ip():
    return request.remote_addr or "0.0.0.0"


def _ip_hash():
    if not has_request_context():
        return ""
    secret = current_app.secret_key or "pretgo-password-reset"
    material = str(secret).encode("utf-8")
    return hmac.new(
        material, _client_ip().encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _audit(event, **fields):
    """Trace l'événement sans jeton, sans mot de passe et sans IP brute."""
    store = current_app.extensions.get("fabsuite_audit")
    if store is None:
        return
    payload = {"ip": _ip_hash()}
    payload.update(fields)
    store.record(event, **payload)


def smtp_settings(conn):
    """Lit les réglages SMTP et l'adresse de référence du compte admin."""
    use_tls = get_setting("rappel_email_use_tls", "1", conn=conn) == "1"
    use_ssl = get_setting("rappel_email_use_ssl", "0", conn=conn) == "1"
    if use_tls and use_ssl:
        use_tls = False
    try:
        port = int(
            get_setting("rappel_email_smtp_port", "587", conn=conn) or "587"
        )
    except (TypeError, ValueError):
        port = 587
    return {
        "host": (get_setting("rappel_email_smtp_host", "", conn=conn) or "").strip(),
        "port": port,
        "user": (get_setting("rappel_email_smtp_user", "", conn=conn) or "").strip(),
        "password": get_setting("rappel_email_smtp_password", "", conn=conn) or "",
        "use_tls": use_tls,
        "use_ssl": use_ssl,
        "from_email": (
            get_setting("rappel_email_from", "", conn=conn) or ""
        ).strip(),
        "reply_to": (
            get_setting("rappel_email_reply_to", "", conn=conn) or ""
        ).strip(),
        "reference_email": (
            get_setting("rappel_email_reference_email", "", conn=conn) or ""
        ).strip(),
    }


def smtp_configured(conn):
    """Vrai lorsque l'hôte, l'expéditeur et le destinataire sont renseignés."""
    settings = smtp_settings(conn)
    if not settings["host"]:
        return False
    if not settings["from_email"] or "@" not in settings["from_email"]:
        return False
    reference = settings["reference_email"]
    if not reference or "@" not in reference:
        return False
    return True


def reset_rate_limits():
    """Vide les compteurs mémoire (tests et redémarrage)."""
    with _ATTEMPTS_LOCK:
        _REQUEST_ATTEMPTS.clear()
        _TOKEN_FAILURES.clear()


def _recent(entries, now):
    return [stamp for stamp in entries if now - stamp < REQUEST_WINDOW_SECONDS]


def request_limited(ip):
    now = time.monotonic()
    with _ATTEMPTS_LOCK:
        hits = _recent(_REQUEST_ATTEMPTS.get(ip, []), now)
        if hits:
            _REQUEST_ATTEMPTS[ip] = hits
        else:
            _REQUEST_ATTEMPTS.pop(ip, None)
        return len(hits) >= REQUEST_MAX_ATTEMPTS


def record_request(ip):
    now = time.monotonic()
    with _ATTEMPTS_LOCK:
        _REQUEST_ATTEMPTS.setdefault(ip, []).append(now)


def token_limited(ip):
    now = time.monotonic()
    with _ATTEMPTS_LOCK:
        hits = [
            stamp
            for stamp in _TOKEN_FAILURES.get(ip, [])
            if now - stamp < TOKEN_FAILURE_WINDOW_SECONDS
        ]
        if hits:
            _TOKEN_FAILURES[ip] = hits
        else:
            _TOKEN_FAILURES.pop(ip, None)
        return len(hits) >= TOKEN_MAX_FAILURES


def record_token_failure(ip):
    with _ATTEMPTS_LOCK:
        _TOKEN_FAILURES.setdefault(ip, []).append(time.monotonic())


def clear_token_failures(ip):
    with _ATTEMPTS_LOCK:
        _TOKEN_FAILURES.pop(ip, None)


def create_reset_token(conn, username=DEFAULT_ADMIN_USERNAME):
    """Crée un jeton à usage unique et retourne sa valeur en clair.

    Les anciens jetons encore valides du compte sont invalidés : un seul lien
    peut être utilisé, et demander un nouveau lien annule le précédent.
    """
    token = secrets.token_urlsafe(32)
    now = _now()
    expires = now + timedelta(minutes=TOKEN_TTL_MINUTES)
    stamp = _iso(now)
    conn.execute(
        "UPDATE password_reset_tokens SET used_at = ? "
        "WHERE username = ? AND used_at IS NULL",
        (stamp, username),
    )
    conn.execute(
        "DELETE FROM password_reset_tokens "
        "WHERE expires_at < ? OR used_at IS NOT NULL",
        (stamp,),
    )
    conn.execute(
        "INSERT INTO password_reset_tokens "
        "(token_hash, username, created_at, expires_at, request_ip_hash) "
        "VALUES (?, ?, ?, ?, ?)",
        (_hash_token(token), username, stamp, _iso(expires), _ip_hash()),
    )
    conn.commit()
    return token


def find_token(conn, token):
    """Retourne ``(statut, ligne)`` : valid, used, expired, invalid."""
    raw = str(token or "").strip()
    if not raw or len(raw) > 200:
        return "invalid", None
    row = conn.execute(
        "SELECT * FROM password_reset_tokens WHERE token_hash = ?",
        (_hash_token(raw),),
    ).fetchone()
    if row is None:
        return "invalid", None
    if row["used_at"]:
        return "used", row
    expires = _parse_iso(row["expires_at"])
    if expires is None or expires <= _now():
        return "expired", row
    return "valid", row


def mark_token_used(conn, token_hash, username):
    """Consomme le jeton et invalide tous les autres liens du compte."""
    conn.execute(
        "UPDATE password_reset_tokens SET used_at = ? "
        "WHERE token_hash = ? AND used_at IS NULL",
        (_iso(_now()), token_hash),
    )
    conn.execute(
        "UPDATE password_reset_tokens SET used_at = ? "
        "WHERE username = ? AND used_at IS NULL",
        (_iso(_now()), username),
    )
    conn.commit()


def revoke_token(conn, token):
    """Supprime un jeton qui n'a pas pu être envoyé."""
    conn.execute(
        "DELETE FROM password_reset_tokens WHERE token_hash = ?",
        (_hash_token(token),),
    )
    conn.commit()


def validate_new_password(password, confirmation):
    """Retourne un message d'erreur, ou None si le mot de passe est accepté."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return (
            f"Le nouveau mot de passe doit faire au moins "
            f"{MIN_PASSWORD_LENGTH} caractères."
        )
    if password == DEFAULT_ADMIN_PASSWORD:
        return "Choisissez un mot de passe différent de 1234."
    if password != confirmation:
        return "Les deux mots de passe ne correspondent pas."
    return None


def _build_message(settings, token):
    link = url_for("password_reset.form", token=token, _external=True)
    subject = "[PretGo] Réinitialisation du mot de passe administrateur"
    text_body = (
        "Bonjour,\n\n"
        "Une réinitialisation du mot de passe administrateur de PretGo a été "
        "demandée.\n"
        f"Ce lien est valable {TOKEN_TTL_MINUTES} minutes et ne peut être "
        "utilisé qu'une fois :\n\n"
        f"{link}\n\n"
        "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message : "
        "votre mot de passe reste inchangé.\n\n"
        "Message automatique PretGo."
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings["from_email"]
    message["To"] = settings["reference_email"]
    if settings["reply_to"]:
        message["Reply-To"] = settings["reply_to"]
    message.set_content(text_body)
    return message


def send_reset_email(conn, token):
    """Envoie le lien de réinitialisation. Retourne ``(ok, message)``.

    Aucun jeton ni mot de passe n'est journalisé. Le message d'erreur rendu à
    l'utilisateur reste générique.
    """
    settings = smtp_settings(conn)
    if not smtp_configured(conn):
        return False, "L'envoi par email n'est pas configuré."
    smtp_cls = smtplib.SMTP_SSL if settings["use_ssl"] else smtplib.SMTP
    server = None
    try:
        if settings["use_ssl"]:
            server = smtp_cls(
                settings["host"],
                settings["port"],
                context=ssl.create_default_context(),
                timeout=10,
            )
        else:
            server = smtp_cls(
                settings["host"], settings["port"], timeout=10
            )
            if settings["use_tls"]:
                server.starttls(context=ssl.create_default_context())
        if settings["user"]:
            server.login(settings["user"], settings["password"])
        server.send_message(_build_message(settings, token))
        return True, "Lien envoyé."
    except Exception:
        # Le détail technique peut contenir l'hôte, jamais le jeton : on le
        # garde dans le journal applicatif, pas dans la réponse HTTP.
        try:
            current_app.logger.warning(
                "Envoi du lien de réinitialisation PretGo impossible",
                exc_info=True,
            )
        except Exception:
            pass
        return False, "L'envoi du message a échoué."
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
