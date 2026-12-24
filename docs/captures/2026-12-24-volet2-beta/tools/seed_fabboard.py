"""Seed synthétique FabBoard : une slide avec le widget Consommations Fabtrack."""
import json
import os
import sqlite3
import sys

APP_DIR = os.getcwd()
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import models  # noqa: E402

models.init_db()
models.migrate_db()
db = sqlite3.connect(models.DB_PATH)
db.row_factory = sqlite3.Row
widget = db.execute(
    "SELECT id FROM widgets_disponibles WHERE code = 'fabtrack_conso'"
).fetchone()
if not widget:
    cur = db.execute(
        "INSERT INTO widgets_disponibles (code, nom, description, icone, categorie) "
        "VALUES ('fabtrack_conso', 'Consommations Fabtrack', 'Dernières consommations Fabtrack', '📉', 'fabtrack')"
    )
    widget_id = cur.lastrowid
else:
    widget_id = widget["id"]
layout = db.execute("SELECT id FROM layouts WHERE code = 'small'").fetchone()
if not layout:
    layout = db.execute("SELECT id FROM layouts ORDER BY id LIMIT 1").fetchone()
db.execute("DELETE FROM slide_widgets")
db.execute("DELETE FROM slides")
db.execute("DELETE FROM sources WHERE type = 'fabtrack'")
cur = db.execute(
    "INSERT INTO sources (nom, type, url, credentials_json, sync_interval_sec, actif) "
    "VALUES ('Fabtrack capture', 'fabtrack', 'http://127.0.0.1:3199', '{}', 60, 1)"
)
source_id = cur.lastrowid
cur = db.execute(
    "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif, ecran, planning_json) "
    "VALUES ('Capture FB-2', ?, 0, 30, 1, 1, '{}')",
    (layout["id"],),
)
slide_id = cur.lastrowid
config = json.dumps({
    "nombre_max": 4,
    "max_items": 4,
    "periode": "annee_scolaire",
    "source_id": source_id,
})
db.execute(
    "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
    "VALUES (?, ?, 0, ?)",
    (slide_id, widget_id, config),
)
db.commit()
db.close()
print("seed fabboard ok", models.DB_PATH, "slide", slide_id, "source", source_id)
