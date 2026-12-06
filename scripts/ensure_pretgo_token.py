#!/usr/bin/env python3
"""Garantit un jeton partagé PretGo/FabBoard dans un fichier .env.

Le jeton est créé une seule fois, en hexadécimal (64 caractères sans caractère
spécial), puis conservé tel quel. Le script ne l'affiche jamais : il indique
seulement s'il l'a créé ou s'il a trouvé une valeur existante.

Usage :
    python3 scripts/ensure_pretgo_token.py .env

Le script est appelé par le GUI local avant ``docker compose``. Le helper
serveur ``fabsuite-ubuntu.sh`` applique la même règle sur son env partagé.
"""

from __future__ import annotations

import argparse
import re
import secrets
from pathlib import Path
from typing import Callable, List, Optional, Tuple

TOKEN_ENV_VAR = "PRETGO_API_TOKEN"
TOKEN_LENGTH = 64
_TOKEN_RE = re.compile(
    r"^(?P<prefix>\s*(?:export\s+)?PRETGO_API_TOKEN\s*=\s*)(?P<value>.*)$"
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


def existing_token(text: str) -> Tuple[bool, Optional[int]]:
    """Retourne (jeton_trouve, index_de_la_premiere_ligne_vide)."""
    empty_index = None
    for index, line in enumerate(text.splitlines()):
        body, _ending = _split_line_ending(line)
        match = _TOKEN_RE.match(body)
        if not match:
            continue
        value = _unquote(match.group("value"))
        if value:
            return True, None
        if empty_index is None:
            empty_index = index
    return False, empty_index


def ensure_pretgo_token(
    env_file: Path | str,
    *,
    token_factory: Callable[[], str] = lambda: secrets.token_hex(32),
) -> Tuple[str, bool]:
    """Écrit le jeton si absent/vide. Retourne (jeton, créé)."""
    path = Path(env_file)
    if not path.exists():
        example = path.with_name(".env.example")
        if example.is_file():
            path.write_bytes(example.read_bytes())
        else:
            path.write_bytes(b"")

    text = path.read_bytes().decode("utf-8")
    found, empty_index = existing_token(text)
    if found:
        for line in text.splitlines():
            body, _ending = _split_line_ending(line)
            match = _TOKEN_RE.match(body)
            if match:
                value = _unquote(match.group("value"))
                if value:
                    return value, False
        return "", False

    token = str(token_factory()).strip()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", token):
        raise ValueError("le générateur doit produire 64 caractères hexadécimaux")

    lines = text.splitlines(keepends=True)
    assignment = f"{TOKEN_ENV_VAR}={token}"
    newline = "\r\n" if "\r\n" in text else "\n"
    replaced = False
    output: List[str] = []
    for line in lines:
        body, ending = _split_line_ending(line)
        match = _TOKEN_RE.match(body)
        if not match:
            output.append(line)
            continue
        if replaced:
            # Une seconde affectation vide écraserait le jeton au chargement.
            continue
        output.append(assignment + (ending or newline))
        replaced = True

    if not replaced:
        if output and not output[-1].endswith(("\n", "\r")):
            output[-1] += newline
        output.append(assignment + newline)

    path.write_bytes("".join(output).encode("utf-8"))
    return token, True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Génère une seule fois le jeton partagé PretGo/FabBoard."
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
        help="ne pas afficher le résultat (le jeton n'est jamais affiché)",
    )
    args = parser.parse_args()

    try:
        _token, created = ensure_pretgo_token(args.env_file)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"[token] ERROR: {exc}")
        return 1

    if not args.quiet:
        if created:
            print(f"[token] {TOKEN_ENV_VAR} généré dans {args.env_file}")
        else:
            print(f"[token] {TOKEN_ENV_VAR} déjà configuré, conservé")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
