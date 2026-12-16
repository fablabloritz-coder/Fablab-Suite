"""Drapeau partagé de l'intégration Pronote de la suite.

L'intégration reste en place (code, routes, tables, données) mais elle est
désactivée par défaut. Pour la réactiver sans ressaisir la configuration,
définir ``FABSUITE_PRONOTE_ENABLED=1`` dans l'environnement (fichier ``.env``
partagé) puis redémarrer les applications concernées (PretGo, FabBoard,
FabHome). Toute autre valeur, ou l'absence de variable, laisse l'intégration
désactivée : aucune requête sortante n'est alors envoyée vers Pronote.
"""

from __future__ import annotations

import os

ENV_VAR = "FABSUITE_PRONOTE_ENABLED"
DEFAULT_ENABLED = False
DISABLED_MESSAGE = "Cette fonctionnalité est désactivée."
_TRUTHY = frozenset({"1", "true", "yes", "on", "oui"})


def enabled(value=None):
    """Indique si l'intégration Pronote est active.

    ``value`` permet à un appelant (configuration Flask de test, par exemple)
    de fournir une valeur explicite. Sans valeur explicite, la variable
    d'environnement ``FABSUITE_PRONOTE_ENABLED`` est lue à chaque appel.
    """
    if value is None:
        value = os.environ.get(ENV_VAR, "")
    return str(value).strip().lower() in _TRUTHY


def app_enabled(app_config, env_name=ENV_VAR):
    """Lit le drapeau depuis la configuration Flask, puis l'environnement."""
    if app_config is not None and env_name in app_config:
        return enabled(app_config.get(env_name))
    return enabled()
