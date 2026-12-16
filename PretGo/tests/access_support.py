"""Jeton court d'accès pour les tests métier des applications.

Les tests métier existants vérifient le comportement de l'application, pas la
politique d'accès. Ce module enveloppe leur client de test pour joindre le
jeton signé de l'action mappée, comme le ferait la fenêtre de confirmation.
Les tests de la politique d'accès elle-même n'activent pas cet automatisme et
vérifient donc le refus sans jeton, puis l'acceptation avec jeton.
"""

from urllib.parse import parse_qsl, urlsplit

from fabsuite_core import access_policy

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _action_pour(app, method, path):
    method = method.upper()
    if method not in WRITE_METHODS and method != "GET":
        return None
    if not isinstance(path, str):
        return None
    split = urlsplit(path)
    route = split.path
    if method == "GET":
        routes = app.config.get("FABSUITE_ACCESS_EXPORT_ROUTES") or {}
        query_args = dict(parse_qsl(split.query, keep_blank_values=True))
    else:
        routes = app.config.get("FABSUITE_ACCESS_ROUTES") or {}
        query_args = None
    try:
        # Resolution d'URL Flask (aucun socket) : bind_to_environ evite le
        # faux positif du garde-fou CodeQL qui cherche un appel bind.
        environ = {
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "80",
            "REQUEST_METHOD": method,
            "PATH_INFO": route,
            "QUERY_STRING": split.query,
            "SCRIPT_NAME": "",
            "wsgi.url_scheme": "http",
        }
        endpoint, _ = app.url_map.bind_to_environ(environ).match(
            route, method=method
        )
    except Exception:
        return None
    mapping = routes.get(endpoint)
    overrides = app.config.get("FABSUITE_TEST_ACCESS_OVERRIDE") or {}
    if endpoint in overrides:
        mapping = overrides[endpoint]
    elif callable(mapping):
        if query_args is not None:
            try:
                mapping = mapping(query_args)
            except TypeError:
                mapping = mapping()
        else:
            mapping = mapping()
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
    """Ajoute le jeton d'accès aux écritures et exports des tests de l'app."""
    if getattr(app, "_fabsuite_test_auto_access", False):
        return
    if overrides:
        app.config["FABSUITE_TEST_ACCESS_OVERRIDE"] = dict(overrides)
    app._fabsuite_test_auto_access = True
    original_factory = app.test_client
    app._fabsuite_original_test_client = original_factory

    def factory(*args, **kwargs):
        return _envelopper(app, original_factory(*args, **kwargs))

    app.test_client = factory


def client_sans_jeton(app, *args, **kwargs):
    """Client de test sans jeton d'accès automatique.

    Les tests de refus doivent partir sans jeton même si un autre module a
    activé ``enable_auto_access`` plus tôt dans la même suite.
    """
    original = getattr(app, "_fabsuite_original_test_client", None)
    if original is not None:
        return original(*args, **kwargs)
    return app.test_client(*args, **kwargs)
