#!/usr/bin/env python3
"""Garantit une clé ``FLASK_SECRET_KEY`` dans un fichier .env.

La clé est créée une seule fois, en hexadécimal (64 caractères), puis conservée
telle quel. Le script ne l'affiche jamais : il indique seulement s'il l'a créée
ou s'il a trouvé une valeur existante. Sans cette clé dans .env, ``docker
compose`` échoue sur FabInventory dès qu'un nouveau shell ne l'exporte pas.

Usage :
    python3 scripts/ensure_secret_key.py .env

Le script est appelé avant ``docker compose`` par le README et par le GUI local.
"""

from __future__ import annotations

import argparse
import re
import secrets
from pathlib import Path
from typing import Callable, List, Tuple

SECRET_ENV_VAR = "FLASK_SECRET_KEY"
_SECRET_RE = re.compile(
    r"^(?P<prefix>\s*(?:export\s+)?FLASK_SECRET_KEY\s*=\s*)(?P<value>.*)$"
)


def _split_line_ending(line: str) -> Tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    if line.endswith("\r"):
        return line[:-1], "\r"
    return line, ""


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1].strip()
    return value


def existing_secret_key(text: str) -> Tuple[bool, str]:
    """Retourne (clé_trouvée, valeur) pour la première affectation non vide."""
    for line in text.splitlines():
        body, _ending = _split_line_ending(line)
        match = _SECRET_RE.match(body)
        if not match:
            continue
        value = _unquote(match.group("value"))
        if value:
            return True, value
    return False, ""


def ensure_secret_key(
    env_file: Path | str,
    *,
    key_factory: Callable[[], str] = lambda: secrets.token_hex(32),
) -> Tuple[str, bool]:
    """Écrit la clé si absente/vide. Retourne (clé, créée)."""
    path = Path(env_file)
    if not path.exists():
        example = path.with_name(".env.example")
        if example.is_file():
            path.write_bytes(example.read_bytes())
        else:
            path.write_bytes(b"")

    text = path.read_bytes().decode("utf-8")
    found, value = existing_secret_key(text)
    if found:
        return value, False

    key = str(key_factory()).strip()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise ValueError("le générateur doit produire 64 caractères hexadécimaux")

    lines = text.splitlines(keepends=True)
    assignment = f"{SECRET_ENV_VAR}={key}"
    newline = "\r\n" if "\r\n" in text else "\n"
    replaced = False
    output: List[str] = []
    for line in lines:
        body, ending = _split_line_ending(line)
        match = _SECRET_RE.match(body)
        if not match:
            output.append(line)
            continue
        if replaced:
            # Une seconde affectation vide écraserait la clé au chargement.
            continue
        output.append(assignment + (ending or newline))
        replaced = True

    if not replaced:
        if output and not output[-1].endswith(("\n", "\r")):
            output[-1] += newline
        output.append(assignment + newline)

    # Écriture volontaire dans .env : la clé doit y être persistée pour Compose.
    # codeql[py/clear-text-storage-sensitive-data]
    path.write_bytes("".join(output).encode("utf-8"))
    return key, True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Génère une seule fois FLASK_SECRET_KEY dans .env."
    )
    parser.add_argument(
        "env_file",
        nargs="?",
        default=".env",
        help="fichier .env à compléter (défaut : .env)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="ne pas afficher le résultat (la clé n'est jamais affichée)",
    )
    args = parser.parse_args()

    try:
        _key, created = ensure_secret_key(args.env_file)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"[secret] ERROR: {exc}")
        return 1

    if not args.quiet:
        if created:
            # N'affiche que le nom de la variable, jamais la clé.
            # codeql[py/clear-text-logging-sensitive-data]
            print(f"[secret] {SECRET_ENV_VAR} généré dans {args.env_file}")
        else:
            # N'affiche que le nom de la variable, jamais la clé.
            # codeql[py/clear-text-logging-sensitive-data]
            print(f"[secret] {SECRET_ENV_VAR} déjà configuré, conservé")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
