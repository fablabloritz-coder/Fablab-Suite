"""Configuration de la connexion Pronote de PretGo.

Priorite des sources : la base PretGo (table ``parametres``) d'abord, puis
les variables d'environnement historiques en repli. Une instance deja
configuree uniquement par ``.env`` continue donc de fonctionner.

Le mot de passe est stocke dans la base PretGo, comme celui du SMTP. Il n'est
jamais reaffiche en clair : le formulaire ne recoit qu'un booleen « mot de
passe enregistre » et un champ vide qui permet seulement de le remplacer. Il
n'est jamais journalise, exporte par les fonctions de l'application, ni inclus
dans une reponse HTML ou API. Seuls l'URL, l'identifiant, l'espace, le PIN et
le nom d'appareil peuvent etre reaffiches.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.parse import urlparse

import database
from fabsuite_core import pronote as _pronote_feature

PRONOTE_FEATURE_ENV = _pronote_feature.ENV_VAR
PRONOTE_DISABLED_MESSAGE = _pronote_feature.DISABLED_MESSAGE


def pronote_enabled() -> bool:
    """Drapeau partagé, désactivé par défaut, surchargeable par la config Flask."""
    try:
        from flask import current_app, has_app_context
        if has_app_context():
            return _pronote_feature.app_enabled(current_app.config)
    except Exception:  # noqa: BLE001 - hors requete Flask, lire l'environnement
        pass
    return _pronote_feature.enabled()


SETTING_URL = "pronote_url"
SETTING_USERNAME = "pronote_username"
SETTING_PASSWORD = "pronote_password"
SETTING_SPACE = "pronote_space"
SETTING_ACCOUNT_PIN = "pronote_account_pin"
SETTING_DEVICE_NAME = "pronote_device_name"

ENV_URL = "PRONOTE_URL"
ENV_USERNAME = "PRONOTE_USERNAME"
ENV_PASSWORD = "PRONOTE_PASSWORD"
ENV_SPACE = "PRONOTE_SPACE"
ENV_ACCOUNT_PIN = "PRONOTE_ACCOUNT_PIN"
ENV_DEVICE_NAME = "PRONOTE_DEVICE_NAME"

DEFAULT_SPACE = "viescolaire"
SUPPORTED_SPACES = (DEFAULT_SPACE,)

PRONOTE_SETTINGS_PATH = "/admin/reglages#section-pronote"
CONFIGURE_HINT = (
    "Configurez la connexion dans PretGo : Réglages → Connexion Pronote "
    f"({PRONOTE_SETTINGS_PATH})."
)

URL_REQUIRED_MESSAGE = "L'URL Pronote est obligatoire."
URL_INVALID_MESSAGE = (
    "URL Pronote invalide : une adresse http(s) complète est attendue, "
    "sans identifiants intégrés."
)
USERNAME_REQUIRED_MESSAGE = "L'identifiant Pronote est obligatoire."
PASSWORD_REQUIRED_MESSAGE = (
    "Le mot de passe est obligatoire pour enregistrer la connexion Pronote "
    "en base."
)
SPACE_ERROR_MESSAGE = (
    "Espace Pronote non pris en charge : seul « viescolaire » est accepté."
)


class PronoteConfigError(Exception):
    """Configuration Pronote invalide, avec un code stable pour l'interface."""

    def __init__(self, message: str, *, code: str = "config_invalide") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PronoteConfig:
    """Connexion Pronote resolue. Le mot de passe est masque du repr."""

    url: str
    username: str
    password: str = field(repr=False)
    space: str = DEFAULT_SPACE
    account_pin: str = field(default="", repr=False)
    device_name: str = ""
    source: str = "none"


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _value(key: str) -> str:
    return str(database.get_setting(key, "") or "")


def _db_values() -> dict[str, str]:
    return {
        "url": _value(SETTING_URL),
        "username": _value(SETTING_USERNAME),
        "password": _value(SETTING_PASSWORD),
        "space": _value(SETTING_SPACE),
        "account_pin": _value(SETTING_ACCOUNT_PIN),
        "device_name": _value(SETTING_DEVICE_NAME),
    }


def _env_values() -> dict[str, str]:
    return {
        "url": _env(ENV_URL),
        "username": _env(ENV_USERNAME),
        "password": _env(ENV_PASSWORD),
        "space": _env(ENV_SPACE),
        "account_pin": _env(ENV_ACCOUNT_PIN),
        "device_name": _env(ENV_DEVICE_NAME),
    }


def normalize_space(value: str) -> str:
    """Normalise l'espace Pronote ; refuse tout espace non pris en charge."""
    space = (value or "").strip().lower()
    if space in ("", "auto"):
        return DEFAULT_SPACE
    if space not in SUPPORTED_SPACES:
        raise PronoteConfigError(SPACE_ERROR_MESSAGE, code="espace_inconnu")
    return space


def validate_config(config: PronoteConfig) -> None:
    """Valide les champs obligatoires sans jamais inclure de secret au message."""
    url = (config.url or "").strip()
    if not url:
        raise PronoteConfigError(URL_REQUIRED_MESSAGE, code="url_manquante")
    parsed = urlparse(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or parsed.username
        or parsed.password
    ):
        raise PronoteConfigError(URL_INVALID_MESSAGE, code="url_invalide")
    if not (config.username or "").strip():
        raise PronoteConfigError(
            USERNAME_REQUIRED_MESSAGE, code="identifiant_manquant"
        )
    if not config.password:
        raise PronoteConfigError(
            PASSWORD_REQUIRED_MESSAGE, code="mot_de_passe_manquant"
        )
    normalize_space(config.space)


def _complete(values: Mapping[str, str]) -> bool:
    return bool(
        (values.get("url") or "").strip()
        and (values.get("username") or "").strip()
        and values.get("password")
    )


def _space_is_valid(value: str) -> bool:
    try:
        normalize_space(value)
    except PronoteConfigError:
        return False
    return True


def load_db_config() -> Optional[PronoteConfig]:
    """Configuration complete de la base, ou ``None`` si elle est incomplete."""
    values = _db_values()
    if not _complete(values) or not _space_is_valid(values["space"]):
        return None
    return PronoteConfig(
        url=values["url"].strip(),
        username=values["username"].strip(),
        password=values["password"],
        space=normalize_space(values["space"]),
        account_pin=values["account_pin"].strip(),
        device_name=values["device_name"].strip(),
        source="db",
    )


def load_env_config() -> Optional[PronoteConfig]:
    """Configuration historique du ``.env``, ou ``None`` si elle est incomplete."""
    values = _env_values()
    if not _complete(values) or not _space_is_valid(values["space"]):
        return None
    return PronoteConfig(
        url=values["url"],
        username=values["username"],
        password=values["password"],
        space=normalize_space(values["space"]),
        account_pin=values["account_pin"],
        device_name=values["device_name"],
        source="env",
    )


def load_effective_config() -> Optional[PronoteConfig]:
    """Base PretGo d'abord, puis variables d'environnement en repli."""
    return load_db_config() or load_env_config()


def describe_sources() -> dict[str, Any]:
    """Etat affichable dans les reglages, sans jamais exposer le mot de passe."""
    db = _db_values()
    env = _env_values()
    db_complete = _complete(db) and _space_is_valid(db["space"])
    env_complete = _complete(env) and _space_is_valid(env["space"])
    effective = load_db_config() or load_env_config()
    source = "db" if db_complete else ("env" if env_complete else "none")

    labels = {
        "db": "Base PretGo",
        "env": "Variables d'environnement (repli)",
        "none": "Non configuré",
    }
    notes = {
        "db": (
            "La base PretGo est prioritaire"
            + (
                " ; les variables d'environnement ne sont pas utilisées."
                if env_complete
                else "."
            )
        ),
        "env": (
            "Aucune configuration complète en base : repli sur les variables "
            "d'environnement. Enregistrez le formulaire en ressaisissant le mot "
            "de passe pour passer à la base."
        ),
        "none": (
            "Aucune connexion complète. Renseignez les champs et enregistrez, "
            "ou utilisez les variables d'environnement en repli."
        ),
    }

    values = effective
    display = {
        "url": values.url if values else db["url"],
        "username": values.username if values else db["username"],
        "space": values.space if values else (db["space"] or DEFAULT_SPACE),
        "account_pin": values.account_pin if values else db["account_pin"],
        "device_name": values.device_name if values else db["device_name"],
        "source": source,
        "source_label": labels[source],
        "source_note": notes[source],
        "db_complete": db_complete,
        "db_present": any(db.values()),
        "env_complete": env_complete,
        "password_saved": bool(
            (values and values.password) or db["password"] or env["password"]
        ),
        "password_in_db": bool(db["password"]),
        "password_in_env": bool(env["password"]),
    }
    return display


def save_config(
    *,
    url: str,
    username: str,
    password: str,
    space: str = DEFAULT_SPACE,
    account_pin: str = "",
    device_name: str = "",
) -> PronoteConfig:
    """Enregistre la connexion en base ; un mot de passe vide garde l'ancien.

    Le mot de passe n'est jamais renvoye ni journalise par cette fonction.
    """
    stored_password = _value(SETTING_PASSWORD)
    candidate = PronoteConfig(
        url=(url or "").strip(),
        username=(username or "").strip(),
        password=password or stored_password,
        space=normalize_space(space),
        account_pin=(account_pin or "").strip(),
        device_name=(device_name or "").strip(),
        source="db",
    )
    validate_config(candidate)

    conn = database.get_db()
    try:
        for key, value in (
            (SETTING_URL, candidate.url),
            (SETTING_USERNAME, candidate.username),
            (SETTING_PASSWORD, candidate.password),
            (SETTING_SPACE, candidate.space),
            (SETTING_ACCOUNT_PIN, candidate.account_pin),
            (SETTING_DEVICE_NAME, candidate.device_name),
        ):
            database.set_setting(key, value, conn=conn)
        conn.commit()
    finally:
        conn.close()
    return candidate


def build_test_config(
    *,
    url: str,
    username: str,
    password: str,
    space: str = DEFAULT_SPACE,
    account_pin: str = "",
    device_name: str = "",
) -> PronoteConfig:
    """Construit la configuration du bouton de test sans rien enregistrer.

    Un mot de passe vide reprend celui de la source active (base puis env),
    pour permettre de tester une URL ou un identifiant sans le retaper.
    """
    effective = load_effective_config()
    candidate = PronoteConfig(
        url=(url or "").strip(),
        username=(username or "").strip(),
        password=password or (effective.password if effective else ""),
        space=normalize_space(space),
        account_pin=(account_pin or "").strip(),
        device_name=(device_name or "").strip(),
        source="test",
    )
    validate_config(candidate)
    return candidate
