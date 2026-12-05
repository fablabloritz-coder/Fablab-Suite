#!/usr/bin/env python3
"""Diagnostic de faisabilite Pronote avec pronotepy.

Ce script est volontairement isole du reste de FabLab Suite. Il ne modifie
aucune donnee Pronote : il se connecte, lit ce que le compte a le droit de
voir, puis affiche un rapport lisible.

Les identifiants ne sont jamais ecrits dans ce fichier. Ils sont lus dans
l'environnement ou dans tools/pronote/.env (voir .env.example).

Trois modes de connexion :
  - password : identifiant + mot de passe, sur l'URL Pronote directe ;
  - qrcode   : JSON du QR code du client desktop + PIN a 4 chiffres ;
  - token    : jeton exporte apres une connexion QR (ou fichier credentials).

Documentation : tools/pronote/README.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata
import json
import logging
import os
import posixpath
import re
import socket
import sys
import traceback
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HERE = Path(__file__).resolve().parent
DEFAULT_ENV_FILE = HERE / ".env"

SPACE_FILES = {
    "eleve": "eleve.html",
    "parent": "parent.html",
    "viescolaire": "viescolaire.html",
}
SPACE_CLASSES = {
    "eleve": "Client",
    "parent": "ParentClient",
    "viescolaire": "VieScolaireClient",
}
SPACE_LABELS = {
    "eleve": "espace eleve",
    "parent": "espace parent",
    "viescolaire": "espace vie scolaire",
}
UNSUPPORTED_SPACES = {
    "professeur.html": "espace professeur",
    "administratif.html": "espace administration",
    "administration.html": "espace administration",
    "direction.html": "espace direction",
    "secretariat.html": "espace secretariat",
}

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_UNSUPPORTED = 4
EXIT_NETWORK = 5

MODE_LABELS = {
    "password": "mot de passe direct",
    "qrcode": "QR code + PIN",
    "token": "jeton de session",
}


class ConfigError(Exception):
    """Configuration locale incomplete ou invalide."""


class UnsupportedSpaceError(Exception):
    """Espace Pronote que pronotepy ne sait pas piloter."""


@dataclass
class Config:
    mode: str
    space: str
    url: str
    day: dt.date
    student: Optional[str] = None
    save_path: Optional[Path] = None
    credentials_path: Optional[Path] = None
    credentials: Optional[dict[str, Any]] = None
    qr_code: Optional[dict[str, Any]] = None
    qr_pin: Optional[str] = None
    uuid: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    token_login: Optional[str] = None
    token: Optional[str] = None


@dataclass
class StudentHit:
    name: str
    class_name: str
    source: str
    obj: Any
    class_obj: Any = None


def _clean(value: str, limit: int = 500) -> str:
    text = " ".join(str(value).replace("\r", " ").replace("\n", " ").split())
    return text if len(text) <= limit else text[:limit] + "..."


def _env(name: str) -> Optional[str]:
    value = os.environ.get(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _required_env(name: str, hint: str) -> str:
    value = _env(name)
    if not value:
        raise ConfigError(f"{name} est absent ou vide. {hint}")
    return value


def load_env_file(path: Path) -> bool:
    """Charge un fichier .env simple, sans dependance externe."""
    if not path.is_file():
        return False
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        # Une variable deja definie dans l'environnement est prioritaire.
        os.environ.setdefault(key, value)
    return True


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Diagnostic de faisabilite Pronote avec pronotepy.",
    )
    parser.add_argument(
        "--env-file",
        default=str(DEFAULT_ENV_FILE),
        help="Fichier .env a charger (defaut : tools/pronote/.env).",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "password", "qrcode", "token"),
        default="auto",
        help="Mode de connexion (defaut : auto selon les variables presentes).",
    )
    parser.add_argument(
        "--space",
        choices=("auto", "eleve", "parent", "viescolaire"),
        default="auto",
        help="Espace Pronote (defaut : deduit de l'URL, sinon eleve).",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="URL Pronote directe, sans ENT (sinon PRONOTE_URL).",
    )
    parser.add_argument(
        "--student",
        default=None,
        help="Nom d'un eleve dont on veut tester l'emploi du temps du jour.",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Date au format AAAA-MM-JJ (defaut : aujourd'hui).",
    )
    parser.add_argument(
        "--save-credentials",
        default=None,
        help="Fichier JSON ou ecrire le jeton de session (jamais affiche).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Afficher la trace Python complete en cas d'erreur.",
    )
    return parser.parse_args(argv)


def _validate_url(raw_url: str) -> Any:
    raw_url = raw_url.strip()
    if not raw_url:
        raise ConfigError(
            "PRONOTE_URL est vide. Indique l'URL Pronote directe, par exemple "
            "https://0123456a.index-education.net/pronote/eleve.html"
        )
    try:
        parts = urlsplit(raw_url)
    except ValueError as exc:
        raise ConfigError(f"URL Pronote invalide : {exc}") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(
            "L'URL Pronote doit commencer par http:// ou https:// et contenir un domaine."
        )
    return parts


def _space_from_name(name: str) -> Optional[str]:
    """Deduit l'espace Pronote depuis le nom de page, ou leve une erreur."""
    name = name.lower()
    if name.startswith("mobile."):
        name = name[7:]
    for space, filename in SPACE_FILES.items():
        if name == filename:
            return space
    if name in UNSUPPORTED_SPACES:
        raise UnsupportedSpaceError(
            f"L'URL pointe vers {name!r} ({UNSUPPORTED_SPACES[name]}), "
            "que pronotepy ne gere pas."
        )
    if name.endswith(".html"):
        raise UnsupportedSpaceError(
            f"La page {name!r} n'est pas reconnue. Utilise une URL terminant par "
            "eleve.html, parent.html ou viescolaire.html."
        )
    return None


def _prepare_url(
    raw_url: str,
    requested_space: str,
    *,
    force_login: bool,
) -> tuple[str, str]:
    """Normalise l'URL directe et ajoute login=true si demande."""
    parts = _validate_url(raw_url)
    basename = posixpath.basename(parts.path).lower()

    try:
        detected = _space_from_name(basename)
    except UnsupportedSpaceError:
        if requested_space == "auto":
            raise
        detected = None

    if requested_space != "auto":
        space = requested_space
    elif detected:
        space = detected
    else:
        space = "eleve"
        print(
            "[i] URL sans page d'espace : j'ajoute eleve.html. "
            "Pour un compte vie scolaire, utilise --space viescolaire."
        )

    if basename.endswith(".html"):
        if requested_space != "auto" and detected != requested_space:
            path = posixpath.join(posixpath.dirname(parts.path), SPACE_FILES[space])
        else:
            path = parts.path
    else:
        path = parts.path.rstrip("/") + "/" + SPACE_FILES[space]

    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if force_login:
        query["login"] = "true"
    url = urlunsplit(
        (parts.scheme, parts.netloc, path, urlencode(query, doseq=True), parts.fragment)
    )
    return url, space


def _pick_mode(args: argparse.Namespace) -> str:
    if args.mode != "auto":
        return args.mode
    if _env("PRONOTE_CREDENTIALS_FILE"):
        return "token"
    if _env("PRONOTE_TOKEN"):
        return "token"
    if _env("PRONOTE_QR_JSON"):
        return "qrcode"
    if _env("PRONOTE_PASSWORD"):
        return "password"
    raise ConfigError(
        "Aucun identifiant trouve. Copie tools/pronote/.env.example vers "
        "tools/pronote/.env, puis renseigne PRONOTE_URL et soit "
        "PRONOTE_USERNAME/PRONOTE_PASSWORD, soit PRONOTE_QR_JSON/PRONOTE_PIN, "
        "soit PRONOTE_TOKEN."
    )


def _load_credentials_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"Fichier de credentials introuvable : {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Fichier de credentials illisible : {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Le fichier de credentials doit contenir un objet JSON.")
    missing = [
        key
        for key in ("pronote_url", "username", "password", "uuid")
        if not isinstance(data.get(key), str) or not data.get(key)
    ]
    if missing:
        raise ConfigError(
            "Le fichier de credentials est incomplet ; cles manquantes : "
            + ", ".join(missing)
        )
    return data


def resolve_config(args: argparse.Namespace) -> Config:
    # PRONOTE_SPACE sert de valeur par defaut ; --space reste prioritaire.
    env_space = _env("PRONOTE_SPACE")
    if args.space == "auto" and env_space and env_space != "auto":
        if env_space not in SPACE_FILES:
            raise ConfigError(
                "PRONOTE_SPACE doit valoir eleve, parent, viescolaire ou auto."
            )
        args.space = env_space

    mode = _pick_mode(args)

    if args.date:
        try:
            day = dt.date.fromisoformat(args.date)
        except ValueError as exc:
            raise ConfigError("--date doit etre au format AAAA-MM-JJ.") from exc
    else:
        day = dt.date.today()

    save_path = (
        Path(args.save_credentials).expanduser() if args.save_credentials else None
    )

    if mode == "qrcode":
        qr_raw = _required_env(
            "PRONOTE_QR_JSON",
            "Colle le JSON brut du QR code du client desktop (une seule ligne).",
        )
        try:
            qr_code = json.loads(qr_raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(
                "PRONOTE_QR_JSON doit etre le JSON brut du QR code, sans texte autour."
            ) from exc
        if not isinstance(qr_code, dict):
            raise ConfigError("PRONOTE_QR_JSON doit contenir un objet JSON.")
        for key in ("login", "jeton", "url"):
            if not isinstance(qr_code.get(key), str) or not qr_code.get(key):
                raise ConfigError(f"Le QR code ne contient pas la cle {key!r}.")
        qr_url = qr_code["url"]
        _validate_url(qr_url)
        qr_space = _space_from_name(posixpath.basename(urlsplit(qr_url).path))
        if not qr_space:
            raise UnsupportedSpaceError(
                "Le QR code ne pointe pas vers une page eleve.html, parent.html "
                "ou viescolaire.html."
            )
        if args.space != "auto" and args.space != qr_space:
            raise ConfigError(
                f"Le QR code correspond a l'espace {qr_space!r}, pas a "
                f"{args.space!r}. Retire --space."
            )
        pin = _required_env("PRONOTE_PIN", "C'est le code a 4 chiffres du QR code.")
        if not re.fullmatch(r"\d{4}", pin):
            raise ConfigError("PRONOTE_PIN doit contenir exactement 4 chiffres.")
        return Config(
            mode=mode,
            space=qr_space,
            url=qr_url,
            day=day,
            student=args.student,
            save_path=save_path,
            qr_code=qr_code,
            qr_pin=pin,
            uuid=_required_env(
                "PRONOTE_UUID",
                "Choisis une chaine unique et garde-la identique entre les essais.",
            ),
        )

    if mode == "token":
        credentials_env = _env("PRONOTE_CREDENTIALS_FILE")
        if credentials_env:
            credentials_path = Path(credentials_env).expanduser()
            if not credentials_path.is_absolute():
                credentials_path = HERE / credentials_path
            credentials = _load_credentials_file(credentials_path)
            credentials_space = _space_from_name(
                posixpath.basename(urlsplit(credentials["pronote_url"]).path)
            )
            if not credentials_space:
                raise UnsupportedSpaceError(
                    "L'URL du fichier de credentials ne pointe pas vers un espace "
                    "eleve.html, parent.html ou viescolaire.html."
                )
            if args.space != "auto" and args.space != credentials_space:
                raise ConfigError(
                    "Le jeton est lie a l'espace "
                    f"{credentials_space!r} ; retire --space."
                )
            return Config(
                mode=mode,
                space=credentials_space,
                url=credentials["pronote_url"],
                day=day,
                student=args.student,
                # Un jeton change a chaque connexion : on reecrit le fichier.
                save_path=save_path or credentials_path,
                credentials_path=credentials_path,
                credentials=credentials,
            )

        raw_url = args.url or _env("PRONOTE_URL")
        if not raw_url:
            raise ConfigError(
                "PRONOTE_URL est requis en mode token (ou renseigne "
                "PRONOTE_CREDENTIALS_FILE)."
            )
        url, space = _prepare_url(raw_url, args.space, force_login=True)
        token_login = _env("PRONOTE_TOKEN_LOGIN") or _env("PRONOTE_LOGIN")
        if not token_login:
            raise ConfigError(
                "PRONOTE_TOKEN_LOGIN est absent. C'est le champ 'username' exporte "
                "par qrcode_login, pas ton identifiant habituel."
            )
        return Config(
            mode=mode,
            space=space,
            url=url,
            day=day,
            student=args.student,
            save_path=save_path,
            uuid=_required_env(
                "PRONOTE_UUID",
                "Le UUID doit etre identique a celui utilise lors de la creation du jeton.",
            ),
            token_login=token_login,
            token=_required_env("PRONOTE_TOKEN", "C'est le champ 'password' du jeton."),
        )

    # mode == "password"
    raw_url = args.url or _env("PRONOTE_URL")
    if not raw_url:
        raise ConfigError(
            "PRONOTE_URL est requis. Exemple : "
            "https://0123456a.index-education.net/pronote/eleve.html"
        )
    url, space = _prepare_url(raw_url, args.space, force_login=True)
    return Config(
        mode=mode,
        space=space,
        url=url,
        day=day,
        student=args.student,
        save_path=save_path,
        username=_required_env(
            "PRONOTE_USERNAME", "Ton identifiant Pronote (pas ton identifiant ENT)."
        ),
        password=_required_env(
            "PRONOTE_PASSWORD", "Ton mot de passe Pronote (pas ton mot de passe ENT)."
        ),
    )


def import_pronotepy() -> Optional[Any]:
    try:
        import pronotepy  # type: ignore[import-not-found]
    except ImportError:
        print("[ECHEC] La dependance pronotepy n'est pas installee.")
        print("  Installe-la avec :")
        print(f'  "{sys.executable}" -m pip install -r "{HERE / "requirements.txt"}"')
        return None
    try:
        version = importlib.metadata.version("pronotepy")
    except importlib.metadata.PackageNotFoundError:
        version = getattr(pronotepy, "__version__", "inconnue")
    print(f"pronotepy : {version}")
    return pronotepy


def _client_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if value := _env("PRONOTE_ACCOUNT_PIN"):
        kwargs["account_pin"] = value
    if value := _env("PRONOTE_DEVICE_NAME"):
        kwargs["device_name"] = value
    if value := _env("PRONOTE_CLIENT_IDENTIFIER"):
        kwargs["client_identifier"] = value
    return kwargs


def login(cfg: Config, pronotepy: Any) -> Any:
    class_name = SPACE_CLASSES[cfg.space]
    client_class = getattr(pronotepy, class_name)
    kwargs = _client_kwargs()

    if cfg.mode == "qrcode":
        return client_class.qrcode_login(
            cfg.qr_code,
            cfg.qr_pin,
            cfg.uuid,
            **kwargs,
        )

    if cfg.mode == "token":
        if cfg.credentials:
            credentials = cfg.credentials
            token_kwargs = {
                "pronote_url": credentials["pronote_url"],
                "username": credentials["username"],
                "password": credentials["password"],
                "uuid": credentials["uuid"],
                **kwargs,
            }
            if credentials.get("client_identifier") and "client_identifier" not in token_kwargs:
                token_kwargs["client_identifier"] = credentials["client_identifier"]
            return client_class.token_login(**token_kwargs)
        return client_class.token_login(
            pronote_url=cfg.url,
            username=cfg.token_login,
            password=cfg.token,
            uuid=cfg.uuid,
            **kwargs,
        )

    return client_class(
        pronote_url=cfg.url,
        username=cfg.username,
        password=cfg.password,
        **kwargs,
    )


def _display_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def print_config(cfg: Config) -> None:
    print(f"Mode de connexion : {MODE_LABELS[cfg.mode]}")
    print(f"Espace vise : {SPACE_LABELS[cfg.space]}")
    print(f"URL : {_display_url(cfg.url)}")
    print(f"Date du diagnostic : {cfg.day:%d/%m/%Y}")
    if cfg.student:
        print(f"Eleve demande : {cfg.student}")
    if cfg.save_path and cfg.mode in ("qrcode", "token"):
        print(f"Jeton de session : sera ecrit dans {cfg.save_path}")
    print("Identifiants : jamais affiches par ce script.")


def _exception_names(exc: BaseException) -> set[str]:
    return {cls.__name__ for cls in type(exc).__mro__}


def _is_network_error(exc: BaseException) -> bool:
    module = type(exc).__module__
    names = _exception_names(exc)
    return (
        "requests" in module
        or "urllib3" in module
        or "socket" in module
        or names
        & {
            "ConnectionError",
            "ConnectTimeout",
            "ReadTimeout",
            "Timeout",
            "SSLError",
            "ProxyError",
            "NewConnectionError",
        }
    )


def report_login_error(exc: BaseException, cfg: Config) -> int:
    names = _exception_names(exc)
    print(f"\n[ECHEC] Connexion impossible ({type(exc).__name__}).")
    detail = _clean(str(exc))
    if detail:
        print(f"  Detail : {detail}")

    if _is_network_error(exc):
        print("  Le serveur Pronote n'a pas repondu (reseau, DNS, proxy ou SSL).")
        print("  Verifie que l'URL est accessible depuis ce poste, sans ENT.")
        return EXIT_NETWORK

    if "QRCodeDecryptError" in names:
        print("  Le PIN du QR code est faux, ou le QR code a expire (10 minutes).")
        print("  Regenere un QR code dans le client desktop et reessaie rapidement.")
        return EXIT_AUTH

    if "MFAError" in names:
        print("  Le compte demande une double authentification.")
        print("  Renseigne PRONOTE_ACCOUNT_PIN et PRONOTE_DEVICE_NAME dans .env.")
        return EXIT_AUTH

    if "CryptoError" in names:
        print("  Mot de passe refuse, ou echange chiffre impossible.")
        print("  Verifie le mot de passe Pronote direct (pas celui de l'ENT).")
        return EXIT_AUTH

    if "ENTLoginError" in names:
        print("  Le serveur demande une connexion via l'ENT.")
        print("  Ce script ne passe volontairement pas par l'ENT ; utilise une URL")
        print("  directe .../pronote/eleve.html?login=true ou le mode QR code.")
        return EXIT_AUTH

    if "ExpiredObject" in names:
        print("  La session a expire pendant le diagnostic. Relance le script.")
        return EXIT_AUTH

    if "PronoteAPIError" in names:
        code = getattr(exc, "pronote_error_code", None)
        message = getattr(exc, "pronote_error_msg", None)
        if code is not None:
            print(f"  Code Pronote : {code}")
        if message:
            print(f"  Message Pronote : {_clean(message)}")
        print("  Causes possibles : identifiants refuses, mauvais espace, ou")
        print("  droits insuffisants pour cette page.")
        if cfg.space != "viescolaire":
            print("  Si le compte est un compte vie scolaire/administration,")
            print("  reessaie avec --space viescolaire.")
        return EXIT_AUTH

    if "ParsingError" in names:
        path = getattr(exc, "path", None)
        if path:
            print(f"  Chemin de donnees inattendu : {path}")
        print("  La page ou la version de Pronote n'est pas geree par pronotepy.")
        print("  Verifie l'espace (eleve/parent/viescolaire) et la version Pronote.")
        return EXIT_UNSUPPORTED

    if names & {
        "UnsupportedOperation",
        "DataError",
        "ChildNotFound",
        "KeyError",
        "AttributeError",
        "IndexError",
        "TypeError",
    }:
        print("  Ce profil ou cet espace n'est pas supporte par pronotepy.")
        print("  pronotepy gere bien les comptes eleve, partiellement les comptes")
        print("  parent/vie scolaire, mais pas les pages professeur/administration.")
        return EXIT_UNSUPPORTED

    print("  Erreur non classee. Relance avec --verbose pour voir la trace complete.")
    return EXIT_UNEXPECTED


def show_account(client: Any, cfg: Config) -> None:
    print("\n--- 1. Compte reconnu ---")
    print(f"  Espace utilise : {SPACE_LABELS[cfg.space]} ({type(client).__name__})")
    info = getattr(client, "info", None)
    if info is None:
        print("  [!] client.info est absent : le profil n'a pas ete reconnu.")
        return

    for label, getter in (
        ("Nom", lambda: info.name),
        ("Etablissement", lambda: info.establishment),
        ("Classe", lambda: info.class_name),
    ):
        try:
            value = getter()
            print(f"  {label} : {value or '(non fourni)'}")
        except Exception as exc:  # noqa: BLE001 - diagnostic volontairement tolerant
            print(f"  {label} : illisible ({type(exc).__name__})")

    try:
        raw = info.raw_resource
        genre = raw.get("G") if isinstance(raw, dict) else None
        profile = {4: "eleve", 3: "professeur/personnel"}.get(
            genre, "non documente"
        )
        print(f"  Type de ressource Pronote (G) : {genre} ({profile})")
    except Exception as exc:  # noqa: BLE001
        print(f"  Type de ressource : illisible ({type(exc).__name__})")

    try:
        version = client.func_options["dataSec"]["data"]["General"]["versionPN"]
        print(f"  Version Pronote : {version}")
    except Exception:  # noqa: BLE001
        print("  Version Pronote : illisible")

    print(f"  Mode de connexion interne : {getattr(client, 'login_mode', '?')}")
    print(f"  Semaine : {getattr(client, 'week', '?')}")
    print(f"  Premier lundi : {getattr(client, 'start_day', '?')}")

    try:
        espace = getattr(client, "attributes", {}).get("a", "?")
        print(f"  Indicateur d'espace Pronote (a) : {espace}")
    except Exception:  # noqa: BLE001
        pass


def show_periods(client: Any) -> None:
    print("\n--- 2. Periodes ---")
    try:
        periods = client.periods
    except Exception as exc:  # noqa: BLE001
        print(f"  [!] Periodes illisibles : {type(exc).__name__} : {_clean(str(exc), 200)}")
        print("  C'est un indice fort de compte non eleve / non supporte.")
        return

    if not periods:
        print("  Aucune periode retournee.")
        return

    for period in periods:
        try:
            start = period.start.date() if hasattr(period.start, "date") else period.start
            end = period.end.date() if hasattr(period.end, "date") else period.end
            print(f"  - {period.name} : {start} -> {end}")
        except Exception as exc:  # noqa: BLE001
            print(f"  - (periode illisible : {type(exc).__name__})")


def show_access(client: Any, pronotepy: Any) -> None:
    print("\n--- 3. Classes / eleves accessibles ---")

    if isinstance(client, pronotepy.VieScolaireClient):
        try:
            classes = list(client.classes)
        except Exception as exc:  # noqa: BLE001
            print(f"  [!] Liste des classes illisible : {type(exc).__name__}")
            return
        if not classes:
            print("  Aucune classe accessible (droits insuffisants ?).")
            return
        print(f"  {len(classes)} classe(s) accessible(s) :")
        for class_obj in classes:
            try:
                responsible = " (responsable)" if class_obj.responsible else ""
                grade = f" [{class_obj.grade}]" if class_obj.grade else ""
                print(f"  - {class_obj.name}{grade}{responsible}")
            except Exception as exc:  # noqa: BLE001
                print(f"  - (classe illisible : {type(exc).__name__})")
        return

    if isinstance(client, pronotepy.ParentClient):
        try:
            children = list(client.children)
        except Exception as exc:  # noqa: BLE001
            print(f"  [!] Liste des enfants illisible : {type(exc).__name__}")
            return
        if not children:
            print("  Aucun enfant rattache au compte.")
            return
        print(f"  {len(children)} enfant(s) rattache(s) :")
        for child in children:
            try:
                print(f"  - {child.name} ({child.class_name or 'classe inconnue'})")
            except Exception as exc:  # noqa: BLE001
                print(f"  - (enfant illisible : {type(exc).__name__})")
        return

    print("  Non expose par pronotepy pour un compte eleve.")
    try:
        delegue = client.info.delegue
        if delegue:
            print("  Classes ou l'eleve est delegue : " + ", ".join(delegue))
    except Exception:  # noqa: BLE001
        pass


def _fmt_time(value: Any) -> str:
    if isinstance(value, dt.datetime):
        return value.strftime("%H:%M")
    return str(value)


def print_lessons(lessons: list[Any], day: dt.date) -> None:
    if not lessons:
        print(f"  Aucun cours retourne pour le {day:%d/%m/%Y}.")
        return

    for lesson in sorted(lessons, key=lambda item: str(getattr(item, "start", ""))):
        try:
            subject = getattr(getattr(lesson, "subject", None), "name", None)
            subject = subject or "(matiere inconnue)"
            teacher = getattr(lesson, "teacher_name", None) or "(professeur inconnu)"
            room = getattr(lesson, "classroom", None) or "(salle inconnue)"
            start = _fmt_time(getattr(lesson, "start", "?"))
            end = _fmt_time(getattr(lesson, "end", "?"))
            flags = []
            if getattr(lesson, "canceled", False):
                flags.append("ANNULE")
            status = getattr(lesson, "status", None)
            if status:
                flags.append(str(status))
            suffix = " | " + " / ".join(flags) if flags else ""
            print(f"  - {start}-{end} | {subject} | {teacher} | {room}{suffix}")
        except Exception as exc:  # noqa: BLE001
            print(f"  - (cours illisible : {type(exc).__name__})")


def show_own_timetable(client: Any, cfg: Config) -> None:
    print("\n--- 4. Emploi du temps du compte (jour demande) ---")
    if not hasattr(client, "lessons"):
        print("  Non expose par pronotepy pour cet espace.")
        print("  VieScolaireClient ne fournit pas de methode lessons().")
        return

    try:
        lessons = client.lessons(cfg.day, cfg.day)
    except Exception as exc:  # noqa: BLE001
        print(f"  [!] Emploi du temps illisible : {type(exc).__name__} : {_clean(str(exc), 250)}")
        return
    print_lessons(lessons, cfg.day)


def _normalize_name(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return " ".join(without_accents.casefold().split())


def _student_name(student: Any) -> str:
    return (
        getattr(student, "full_name", None)
        or getattr(student, "name", None)
        or "(nom inconnu)"
    )


def find_student_hits(client: Any, cfg: Config, pronotepy: Any) -> list[StudentHit]:
    query = _normalize_name(cfg.student or "")
    hits: list[StudentHit] = []

    if isinstance(client, pronotepy.ParentClient):
        for child in getattr(client, "children", []) or []:
            try:
                hits.append(
                    StudentHit(
                        name=child.name,
                        class_name=getattr(child, "class_name", "") or "",
                        source="parent",
                        obj=child,
                    )
                )
            except Exception:  # noqa: BLE001
                continue
    elif isinstance(client, pronotepy.VieScolaireClient):
        classes = list(getattr(client, "classes", []) or [])
        print(f"  Lecture des listes d'eleves dans {len(classes)} classe(s)...")
        for class_obj in classes:
            try:
                students = class_obj.students()
            except Exception as exc:  # noqa: BLE001
                print(
                    f"  [!] Classe {getattr(class_obj, 'name', '?')} illisible : "
                    f"{type(exc).__name__}"
                )
                continue
            for student in students:
                hits.append(
                    StudentHit(
                        name=_student_name(student),
                        class_name=getattr(class_obj, "name", "") or "",
                        source="viescolaire",
                        obj=student,
                        class_obj=class_obj,
                    )
                )
    else:
        info = getattr(client, "info", None)
        if info is not None:
            try:
                hits.append(
                    StudentHit(
                        name=info.name,
                        class_name=getattr(info, "class_name", "") or "",
                        source="self",
                        obj=info,
                    )
                )
            except Exception:  # noqa: BLE001
                pass

    if not query:
        return []
    exact = [hit for hit in hits if _normalize_name(hit.name) == query]
    candidates = exact or [hit for hit in hits if query in _normalize_name(hit.name)]

    # Dedoublonne les doublons eventuels (meme nom, meme classe).
    seen: set[tuple[str, str, str]] = set()
    unique: list[StudentHit] = []
    for hit in candidates:
        key = (hit.name, hit.class_name, str(getattr(hit.obj, "id", "")))
        if key not in seen:
            seen.add(key)
            unique.append(hit)
    return unique


def experimental_student_timetable(
    client: Any, hit: StudentHit, cfg: Config, pronotepy: Any
) -> bool:
    print("\n  [!] Emploi du temps d'un AUTRE eleve : tentative experimentale.")
    print("      pronotepy n'expose pas d'API officielle pour cela.")
    print("      Cette requete interne, en lecture seule, peut echouer selon les droits.")

    student = hit.obj
    resource = {"N": str(getattr(student, "id", "")), "G": 4}
    week = client.get_week(cfg.day)
    data = {
        "ressource": resource,
        "avecAbsencesEleve": False,
        "avecConseilDeClasse": True,
        "estEDTPermanence": False,
        "avecAbsencesRessource": True,
        "avecDisponibilites": True,
        "avecInfosPrefsGrille": True,
        "Ressource": resource,
        "NumeroSemaine": week,
        "numeroSemaine": week,
    }

    try:
        response = client.post("PageEmploiDuTemps", 16, data)
        data_sec = response.get("dataSec") if isinstance(response, dict) else None
        payload = data_sec.get("data") if isinstance(data_sec, dict) else None
        raw_lessons = payload.get("ListeCours") if isinstance(payload, dict) else None
        if not isinstance(raw_lessons, list):
            print("  [!] Reponse sans 'ListeCours' : structure inattendue.")
            return False

        lesson_class = pronotepy.dataClasses.Lesson
        lessons: list[Any] = []
        for raw_lesson in raw_lessons:
            try:
                lessons.append(lesson_class(client, raw_lesson))
            except Exception as exc:  # noqa: BLE001
                print(f"  [!] Un cours n'a pas pu etre lu : {type(exc).__name__}")

        day_start = dt.datetime.combine(cfg.day, dt.time.min)
        day_end = dt.datetime.combine(cfg.day, dt.time.max)
        lessons = [
            lesson
            for lesson in lessons
            if isinstance(getattr(lesson, "start", None), dt.datetime)
            and day_start <= lesson.start <= day_end
        ]
        print_lessons(lessons, cfg.day)
        print("  [OK] La requete interne a fonctionne pour cet eleve.")
        print("  Piste techniquement viable, mais non supportee officiellement.")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"  [ECHEC] {type(exc).__name__} : {_clean(str(exc), 300)}")
        print("  Le serveur refuse probablement cet acces, ou la structure a change.")
        print("  Conclusion : pas de recuperation fiable via pronotepy pour ce profil.")
        return False


def show_student(client: Any, cfg: Config, pronotepy: Any) -> None:
    print("\n--- 5. Eleve demande ---")
    print(f"  Recherche : {cfg.student!r}")

    hits = find_student_hits(client, cfg, pronotepy)
    if not hits:
        print("  Aucun eleve trouve.")
        if isinstance(client, pronotepy.VieScolaireClient):
            print("  Verifie l'orthographe, ou que les classes sont bien accessibles.")
        elif isinstance(client, pronotepy.ParentClient):
            print("  Verifie l'orthographe ; les enfants rattaches sont listes ci-dessus.")
        else:
            print("  Ce compte ne voit pas la liste des eleves de l'etablissement.")
        return

    if len(hits) > 1:
        print(f"  {len(hits)} correspondances : precise le nom.")
        for hit in hits[:20]:
            print(f"  - {hit.name} ({hit.class_name or 'classe inconnue'})")
        if len(hits) > 20:
            print(f"  ... et {len(hits) - 20} autre(s).")
        return

    hit = hits[0]
    print(f"  Trouve : {hit.name} ({hit.class_name or 'classe inconnue'})")
    print(f"  Source : {hit.source}")

    if hit.source == "parent":
        try:
            client.set_child(hit.obj)
        except Exception as exc:  # noqa: BLE001
            print(f"  [!] Selection de l'enfant impossible : {type(exc).__name__}")
            return
        print("  Enfant selectionne ; lecture de son emploi du temps...")
        try:
            lessons = client.lessons(cfg.day, cfg.day)
        except Exception as exc:  # noqa: BLE001
            print(f"  [!] Emploi du temps illisible : {type(exc).__name__}")
            return
        print_lessons(lessons, cfg.day)
        return

    if hit.source == "self":
        print("  C'est le compte connecte ; son emploi du temps est deja ci-dessus.")
        return

    experimental_student_timetable(client, hit, cfg, pronotepy)


def save_session_credentials(client: Any, cfg: Config) -> None:
    if not cfg.save_path:
        if cfg.mode in ("qrcode", "token"):
            print(
                "\n[i] Jeton non sauvegarde : un jeton change a chaque connexion. "
                "Utilise --save-credentials pour le conserver."
            )
        return

    if getattr(client, "login_mode", "") != "token":
        print("\n[i] Mode mot de passe : aucun jeton de session a sauvegarder.")
        return

    path = cfg.save_path.expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    if path.name.lower() == ".env":
        print("\n[!] Refus d'ecrire un jeton dans .env ; choisis un fichier .json.")
        return

    try:
        credentials = client.export_credentials()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(credentials, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        print(f"\n[OK] Jeton de session mis a jour dans {path}")
        print("     Ne partage jamais ce fichier ; il permet de se reconnecter.")
    except Exception as exc:  # noqa: BLE001
        print(f"\n[!] Impossible d'ecrire le jeton : {type(exc).__name__} : {_clean(str(exc), 200)}")


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.ERROR, format="%(message)s")
    socket.setdefaulttimeout(30)

    print("=== Diagnostic Pronote / pronotepy ===")
    print("Lecture seule. Aucun identifiant ne sera affiche.\n")

    env_path = Path(args.env_file).expanduser()
    if env_path.is_file():
        load_env_file(env_path)
        print(f"Fichier de configuration : {env_path}")
    elif str(env_path) != str(DEFAULT_ENV_FILE):
        print(f"[ECHEC] Fichier .env introuvable : {env_path}")
        return EXIT_CONFIG
    else:
        print(f"Fichier .env absent ({env_path}) ; variables d'environnement seules.")

    try:
        cfg = resolve_config(args)
    except UnsupportedSpaceError as exc:
        print(f"\n[ECHEC] Espace Pronote non gere : {exc}")
        print("  pronotepy ne gere que les pages eleve.html, parent.html et")
        print("  viescolaire.html. Les pages professeur.html et administratif.html")
        print("  ne sont pas supportees.")
        return EXIT_UNSUPPORTED
    except ConfigError as exc:
        print(f"\n[ECHEC] Configuration incomplete : {exc}")
        print(f"  Modele : {HERE / '.env.example'}")
        return EXIT_CONFIG

    pronotepy = import_pronotepy()
    if pronotepy is None:
        return EXIT_CONFIG

    print()
    print_config(cfg)
    print("\nConnexion en cours...")

    try:
        client = login(cfg, pronotepy)
    except Exception as exc:  # noqa: BLE001
        code = report_login_error(exc, cfg)
        if args.verbose:
            traceback.print_exc()
        return code

    if not getattr(client, "logged_in", False) or not hasattr(client, "info"):
        print("\n[ECHEC] Connexion non validee par le serveur Pronote.")
        print("  Verifie l'URL directe, l'espace et les identifiants.")
        return EXIT_AUTH

    print("\n[OK] Connexion etablie.")
    show_account(client, cfg)
    show_periods(client)
    show_access(client, pronotepy)
    show_own_timetable(client, cfg)
    if cfg.student:
        show_student(client, cfg, pronotepy)

    save_session_credentials(client, cfg)

    print("\n=== Fin du diagnostic ===")
    print("Copie toute cette sortie (en masquant les noms d'eleves si besoin).")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
