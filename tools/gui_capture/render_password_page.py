#!/usr/bin/env python3
"""Rend l'écran « Mot de passe administrateur » en HTML, pour les captures.

Usage :
    python3 tools/gui_capture/render_password_page.py \
        --auth /tmp/auth-avant.py --out /tmp/avant.html --etat avant

Aucune application n'est lancée : le gabarit de `fabsuite_core/auth.py` est
rendu directement, avec les mêmes variables que la route `/admin/password`.
Cela permet de comparer l'avant (ancien fichier) et l'après (fichier courant)
à taille identique.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import jinja2

RACINE = Path(__file__).resolve().parents[2]


def charger_auth(chemin):
    spec = importlib.util.spec_from_file_location("fabsuite_auth_capture", chemin)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--auth", default=str(RACINE / "FabHome" / "fabsuite_core" / "auth.py"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--etat", choices=("avant", "apres", "echec"), default="apres")
    args = parser.parse_args()

    auth = charger_auth(args.auth)
    echecs = []
    if args.etat == "echec":
        echecs = [
            {"app": "fabtrack", "label": "Fabtrack", "cause": "dossier de données non accessible en écriture : droits root."},
            {"app": "pretgo", "label": "PretGo", "cause": "base verrouillée : ferme PretGo, puis réessaie."},
        ]
    page = jinja2.Template(auth._PASSWORD_TEMPLATE).render(
        style=auth._BASE_STYLE,
        brand="FabHome",
        title="Première connexion",
        forced=True,
        username="admin",
        action="/admin/password",
        retry_action="/admin/password/retry",
        logout_url="/admin/logout",
        next="/",
        error=None,
        sso_active=False,
        suite_failed=echecs,
        suite_ok=False,
        min_length=6,
        csrf="",
        logo_url=None,
    )
    Path(args.out).write_text(page, encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
