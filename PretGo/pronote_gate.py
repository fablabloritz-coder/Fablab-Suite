"""Garde des routes Pronote de PretGo.

Quand l'intégration est désactivée (valeur par défaut), les pages liées à
Pronote redirigent proprement avec un message neutre, et les API répondent
503 sans aucun appel réseau. Les routes et les blueprints restent enregistrés.
"""

from __future__ import annotations

from functools import wraps

from flask import flash, jsonify, redirect, url_for

from pronote_config import PRONOTE_DISABLED_MESSAGE, pronote_enabled


def pronote_html_required(endpoint="core.index"):
    """Redirige une page désactivée vers une page propre de l'application."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not pronote_enabled():
                flash(PRONOTE_DISABLED_MESSAGE, "info")
                return redirect(url_for(endpoint))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def pronote_api_required(view):
    """Répond 503 JSON proprement quand l'intégration est désactivée."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not pronote_enabled():
            response = jsonify(
                {
                    "error": PRONOTE_DISABLED_MESSAGE,
                    "code": "feature_disabled",
                }
            )
            response.status_code = 503
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
            return response
        return view(*args, **kwargs)
    return wrapped
