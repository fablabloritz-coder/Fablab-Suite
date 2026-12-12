"""Constantes partagées, sans navigateur ni dépendance Playwright.

Le mode chaos est testé par la suite racine, qui n'installe pas Playwright.
Séparer ces valeurs de `core.py` permet d'importer `chaos` sans lancer de
navigateur.
"""

import re

DB_FILES = {
    "pretgo": "gestion_prets.db",
    "fabtrack": "fabtrack.db",
    "fabhome": "fabhome.db",
    "fabboard": "fabboard.db",
    "fabinventory": "fabinventory.db",
}

# Bruit réseau du bac à sable : les CDN ne répondent pas hors ligne. Ce n'est
# pas un bug de l'application, donc on ne le signale pas.
BRUIT_RESEAU = re.compile(
    r"(favicon"
    r"|net::ERR_(NAME_NOT_RESOLVED|CONNECTION|INTERNET_DISCONNECTED"
    r"|ADDRESS_UNREACHABLE|CONNECTION_REFUSED)"
    r"|Failed to load resource)"
)
