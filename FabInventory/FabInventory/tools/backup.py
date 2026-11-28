"""Cree une sauvegarde FabInventory hors ligne, pour une tache planifiee.

Usage :
    python tools/backup.py [destination.zip]

Sans argument, l'archive est ecrite a cote de la base SQLite. L'outil met a
jour `last_backup_at`, ce qui alimente l'alerte de la page `/sante`.
"""
import os
import sqlite3
import sys
from datetime import datetime

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from app import (  # noqa: E402
    BACKUP_META_LAST_AT,
    BACKUP_META_LAST_NAME,
    BACKUP_META_LAST_SIZE,
    DB_PATH,
    _app_meta_set,
    _build_backup_archive,
)


def main():
    direction = os.path.dirname(os.path.abspath(DB_PATH)) or "."
    destination = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.path.join(
            direction,
            f"FabInventory-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip",
        )
    )
    os.makedirs(os.path.dirname(os.path.abspath(destination)) or ".", exist_ok=True)

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    try:
        content, manifest = _build_backup_archive(db)
        with open(destination, "wb") as handle:
            handle.write(content)
        _app_meta_set(db, BACKUP_META_LAST_AT, manifest["created_at"])
        _app_meta_set(db, BACKUP_META_LAST_NAME, os.path.basename(destination))
        _app_meta_set(db, BACKUP_META_LAST_SIZE, str(len(content)))
        db.commit()
    finally:
        db.close()

    print(destination)
    return 0


if __name__ == "__main__":
    sys.exit(main())
