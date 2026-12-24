"""Seed synthétique FabInventory pour les captures FI-1/FI-2."""
import os
import sqlite3
import sys

APP_DIR = os.getcwd()
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import app as app_module  # noqa: E402

# L'import d'app initialise la base et le compte admin (ADMIN_PASSWORD fourni).
db = sqlite3.connect(app_module.DB_PATH)
db.row_factory = sqlite3.Row
logiciel = db.execute("SELECT id FROM logiciels ORDER BY id LIMIT 1").fetchone()
if not logiciel:
    cur = db.execute(
        "INSERT INTO logiciels (nom, categorie, description, dans_pack_base, actif) "
        "VALUES ('VLC media player', 'Multimédia', 'Lecteur multimédia', 1, 1)"
    )
    logiciel_id = cur.lastrowid
else:
    logiciel_id = logiciel["id"]
db.execute("DELETE FROM demandes")
db.execute("DELETE FROM prof_tokens")
cur = db.execute(
    "INSERT INTO prof_tokens (email, nom, token, actif) VALUES (?, ?, ?, 1)",
    ("prof@example.org", "Ancien Nom FIGE", "tok-capture-1"),
)
db.execute(
    "INSERT INTO demandes (prof_token_id, logiciel_id, precisions, statut, date_demande) "
    "VALUES (?, ?, ?, 'Demandé', '2026-12-20 10:15:00')",
    (cur.lastrowid, logiciel_id, "Demande historique de capture"),
)
db.commit()
db.close()
print("seed fabinventory ok", app_module.DB_PATH)
