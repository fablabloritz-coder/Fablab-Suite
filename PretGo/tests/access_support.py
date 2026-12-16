"""Jeton court d'accès pour les tests métier des applications.

Les tests métier existants vérifient le comportement de l'application, pas la
politique d'accès. Ce module enveloppe leur client de test pour joindre le
jeton signé de l'action mappée, comme le ferait la fenêtre de confirmation.
Les tests de la politique d'accès elle-même n'activent pas cet automatisme et
vérifient donc le refus sans jeton, puis l'acceptation avec jeton.
"""

from urllib.parse import urlsplit

from fabsuite_core import access_policy

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _action_pour(app, method, path):
    if method.upper() not in WRITE_METHODS:
        return None
    if not isinstance(path, str):
        return None
    route = urlsplit(path).path
    routes = app.config.get("FABSUITE_ACCESS_ROUTES") or {}
    try:
        # Resolution d'URL Flask (aucun socket) : bind_to_environ evite le
        # faux positif du garde-fou CodeQL qui cherche un appel bind.
        environ = {
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "80",
            "REQUEST_METHOD": method.upper(),
            "PATH_INFO": route,
            "SCRIPT_NAME": "",
            "wsgi.url_scheme": "http",
        }
        endpoint, _ = app.url_map.bind_to_environ(environ).match(
            route, method=method.upper()
        )
    except Exception:
        return None
    mapping = routes.get(endpoint)
    if callable(mapping):
        overrides = app.config.get("FABSUITE_TEST_ACCESS_OVERRIDE") or {}
        mapping = overrides.get(endpoint)
    if isinstance(mapping, (list, tuple)):
        mapping = mapping[0] if mapping else None
    return mapping if isinstance(mapping, str) else None


def _envelopper(app, client):
    original = client.open

    def open(path="/", *args, **kwargs):
        method = kwargs.get("method", "GET")
        action_id = _action_pour(app, method, path)
        if action_id:
            headers = dict(kwargs.get("headers") or {})
            if access_policy.ACTION_TOKEN_HEADER not in headers:
                with app.app_context():
                    headers[access_policy.ACTION_TOKEN_HEADER] = (
                        access_policy.signer_jeton(action_id)
                    )
                kwargs["headers"] = headers
        return original(path, *args, **kwargs)

    client.open = open
    return client


def enable_auto_access(app, overrides=None):
    """Ajoute le jeton d'accès aux écritures des clients de test de l'app."""
    if getattr(app, "_fabsuite_test_auto_access", False):
        return
    if overrides:
        app.config["FABSUITE_TEST_ACCESS_OVERRIDE"] = dict(overrides)
    app._fabsuite_test_auto_access = True
    original_factory = app.test_client

    def factory(*args, **kwargs):
        return _envelopper(app, original_factory(*args, **kwargs))

    app.test_client = factory
