"""Test de la connexion Pronote, strictement en lecture seule.

Le test ouvre une session, lit la liste des classes (lecture anodine) puis
tente la lecture des menus de la semaine pour detecter le droit
« consulter le menu ». Aucune ecriture n'est envoyee a Pronote et aucune
configuration n'est enregistree : les valeurs du formulaire sont seulement
utilisees en memoire.

Le resultat attendu par l'interface est un dict ``{ok, code, message}``.
Les messages sont fixes par ce module : aucune exception brute, aucun
identifiant et aucun mot de passe ne sont renvoyes.
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any, Callable, Optional

from pronote_config import (
    PRONOTE_DISABLED_MESSAGE,
    PronoteConfig,
    PronoteConfigError,
    pronote_enabled,
    validate_config,
)
from pronote_menus import MenusAccessDenied, MenusError
from pronote_tournee import (
    AUTH_REFUSED_MESSAGE,
    MFA_MESSAGE,
    NOT_CONFIGURED_MESSAGE,
    UNREACHABLE_MESSAGE,
    PronoteAuthError,
    PronoteMFAError,
    PronoteNotConfigured,
    PronoteUnavailable,
    build_client,
)

TEST_TIMEOUT_SECONDS = 8

ClientFactory = Callable[[PronoteConfig], Any]
MenuReader = Callable[[Any], Any]

SUCCESS_MESSAGE = "Connexion Pronote réussie : classes et menus lisibles."
CLASSES_ONLY_MESSAGE = (
    "Connexion Pronote réussie, mais aucun accès aux classes n'a été renvoyé."
)
MENU_FORBIDDEN_MESSAGE = (
    "Connexion réussie, mais le compte n'a pas le droit « consulter le menu ». "
    "La tournée reste utilisable."
)
MENUS_FAILED_MESSAGE = (
    "Connexion réussie, mais la lecture des menus a échoué. "
    "Vérifiez les droits du compte Pronote."
)
TIMEOUT_MESSAGE = (
    "Pronote n'a pas répondu dans le délai imparti (8 secondes). "
    "Vérifiez l'URL et la disponibilité du serveur."
)
UNEXPECTED_MESSAGE = (
    "La connexion Pronote a échoué de façon inattendue. "
    "Vérifiez l'URL et la configuration du compte."
)


def _failure(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "code": code, "message": message}


def _default_client_factory(config: PronoteConfig) -> Any:
    return build_client(config, detailed=True)


def _default_menu_reader(client: Any) -> Any:
    from pronote_menus import fetch_menu_week

    return fetch_menu_week(client, dt.date.today())


def _probe(
    config: PronoteConfig,
    client_factory: Optional[ClientFactory],
    menu_reader: Optional[MenuReader],
) -> dict[str, Any]:
    factory = client_factory or _default_client_factory
    reader = menu_reader or _default_menu_reader

    try:
        client = factory(config)
    except PronoteConfigError as exc:
        return _failure(exc.code, str(exc))
    except PronoteNotConfigured:
        return _failure("pronote_non_configure", NOT_CONFIGURED_MESSAGE)
    except PronoteMFAError:
        return _failure("double_auth_requise", MFA_MESSAGE)
    except PronoteAuthError:
        return _failure("identifiants_refuses", AUTH_REFUSED_MESSAGE)
    except PronoteUnavailable:
        return _failure("injoignable", UNREACHABLE_MESSAGE)
    except Exception:  # noqa: BLE001 - message fixe, jamais l'exception brute
        return _failure("erreur_inattendue", UNEXPECTED_MESSAGE)

    try:
        classes = list(getattr(client, "classes", []) or [])
    except Exception:  # noqa: BLE001
        return _failure(
            "lecture_impossible",
            "Connexion établie, mais la lecture des classes a échoué.",
        )

    if not classes:
        return {
            "ok": True,
            "code": "ok_sans_classes",
            "message": CLASSES_ONLY_MESSAGE,
            "warning": True,
            "classes": 0,
        }

    try:
        reader(client)
    except MenusAccessDenied:
        return {
            "ok": True,
            "code": "menu_forbidden",
            "message": MENU_FORBIDDEN_MESSAGE,
            "warning": True,
            "classes": len(classes),
        }
    except MenusError:
        return {
            "ok": True,
            "code": "menus_indisponibles",
            "message": MENUS_FAILED_MESSAGE,
            "warning": True,
            "classes": len(classes),
        }
    except Exception:  # noqa: BLE001
        return {
            "ok": True,
            "code": "menus_indisponibles",
            "message": MENUS_FAILED_MESSAGE,
            "warning": True,
            "classes": len(classes),
        }

    return {
        "ok": True,
        "code": "ok",
        "message": SUCCESS_MESSAGE,
        "classes": len(classes),
    }


def check_connection(
    config: PronoteConfig,
    *,
    client_factory: Optional[ClientFactory] = None,
    menu_reader: Optional[MenuReader] = None,
    timeout: int = TEST_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Teste une connexion sans rien ecrire, avec une borne de temps."""
    if not pronote_enabled():
        return _failure("feature_disabled", PRONOTE_DISABLED_MESSAGE)
    try:
        validate_config(config)
    except PronoteConfigError as exc:
        return _failure(exc.code, str(exc))

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_probe, config, client_factory, menu_reader)
    try:
        return future.result(timeout=timeout)
    except FutureTimeoutError:
        future.cancel()
        return _failure("timeout", TIMEOUT_MESSAGE)
    finally:
        # Ne pas attendre un appel reseau bloque : la requete doit repondre.
        executor.shutdown(wait=False, cancel_futures=True)
