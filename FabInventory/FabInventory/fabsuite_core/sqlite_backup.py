"""Copie coherente d'une base SQLite, journal WAL inclus."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def copie_coherente(source, destination):
    """Copie ``source`` vers ``destination`` via l'API backup de SQLite.

    La copie inclut les transactions validees qui sont encore dans le journal
    WAL, sans avoir a copier les fichiers ``-wal`` et ``-shm``. La destination
    est controlee avec ``PRAGMA integrity_check`` avant de rendre la main.
    """
    source = Path(source)
    destination = Path(destination)
    if not source.is_file():
        raise FileNotFoundError(f"base SQLite introuvable : {source}")

    uri = source.resolve().as_uri() + "?mode=ro"
    src = sqlite3.connect(uri, uri=True, timeout=30)
    dst = sqlite3.connect(str(destination))
    try:
        src.backup(dst)
        integrite = dst.execute("PRAGMA integrity_check").fetchone()
        if not integrite or integrite[0] != "ok":
            raise RuntimeError(
                f"copie SQLite invalide ({destination}) : {integrite!r}"
            )
    finally:
        dst.close()
        src.close()
