"""Categorie d'inventaire explicite portee par le catalogue logiciels.

Le catalogue du portail sert aussi de reference a l'import : une categorie
declaree sur un logiciel (ou sur un de ses alias) prime sur les mots-cles du
nom et sur la categorie fournie par le script de collecte.
"""
import json
import os
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-catalog-category-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import (  # noqa: E402
    SCHEMA_VERSION,
    _catalog_category_overrides,
    _normalize_software_fields,
    _upsert_snapshot_software_index,
    app,
    get_db,
    init_db,
)

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)


class CatalogInventoryCategoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)

    def _catalog_entry(self, nom, category, aliases=()):
        with app.app_context():
            db = get_db()
            logiciel_id = db.execute(
                "INSERT INTO logiciels (nom, categorie, categorie_inventaire) "
                "VALUES (?, '', ?)",
                (nom, category),
            ).lastrowid
            for alias in aliases:
                db.execute(
                    "INSERT INTO logiciel_aliases "
                    "(logiciel_id, alias_nom, alias_norm) VALUES (?, ?, ?)",
                    (logiciel_id, alias, alias.casefold()),
                )
            db.commit()
            return logiciel_id

    def test_migration_ajoute_la_colonne_et_la_version(self):
        with app.app_context():
            db = get_db()
            columns = {
                row["name"]
                for row in db.execute("PRAGMA table_info(logiciels)").fetchall()
            }
            self.assertIn("categorie_inventaire", columns)
            version = db.execute(
                "SELECT MAX(version) AS v FROM schema_version"
            ).fetchone()["v"]
            self.assertEqual(version, SCHEMA_VERSION)
            self.assertEqual(SCHEMA_VERSION, 18)

    def test_catalogue_prime_sur_les_mots_cles_et_la_categorie_explicite(self):
        self._catalog_entry(
            "Blender Extension: Node Wrangler",
            "addon",
            aliases=("Blender Node Wrangler",),
        )
        with app.app_context():
            db = get_db()
            overrides = _catalog_category_overrides(db)

        sw = {
            "n": "Blender Extension: Node Wrangler",
            "v": "1.0",
            "e": "Blender",
            "src": "Registre",
            "cat": "plugin",
        }
        self.assertEqual(_normalize_software_fields(sw, overrides)[4], "addon")

        # L'alias du catalogue impose la meme categorie au nom collecte.
        sw = {
            "n": "Blender Node Wrangler",
            "v": "1.0",
            "e": "Blender",
            "src": "Registre",
            "cat": "main",
        }
        self.assertEqual(_normalize_software_fields(sw, overrides)[4], "addon")

    def test_import_indexe_la_categorie_du_catalogue(self):
        self._catalog_entry("Microsoft Visual C++ Runtime", "main")
        with app.app_context():
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES ('PC-CATALOGUE', 'pc-catalogue', 'inventory')"
            ).lastrowid
            software = [
                {
                    "n": "Microsoft Visual C++ Runtime",
                    "v": "14.0",
                    "e": "Microsoft",
                    "src": "Registre",
                    "cat": "composant",
                },
                {
                    "n": "Microsoft Visual C++ 2015-2022 Redistributable",
                    "v": "14.0",
                    "e": "Microsoft",
                    "src": "Registre",
                },
            ]
            snapshot_id = db.execute(
                "INSERT INTO snapshots "
                "(master_id, scan_date, software_json, total_software) "
                "VALUES (?, '02/12/2026 10:00', ?, ?)",
                (master_id, json.dumps(software), len(software)),
            ).lastrowid
            _upsert_snapshot_software_index(db, snapshot_id, master_id, software)
            db.commit()
            rows = db.execute(
                "SELECT software_name, software_category FROM software_index "
                "WHERE snapshot_id = ? ORDER BY software_name",
                (snapshot_id,),
            ).fetchall()
            by_name = {row["software_name"]: row["software_category"] for row in rows}

        self.assertEqual(
            by_name["Microsoft Visual C++ Runtime"], "main"
        )
        # Sans entree au catalogue, l'heuristique reste appliquee.
        self.assertEqual(
            by_name["Microsoft Visual C++ 2015-2022 Redistributable"],
            "composant",
        )

    def test_admin_ajoute_et_modifie_la_categorie(self):
        login_admin(self.client)
        response = self.client.post(
            "/admin/logiciels/add",
            data={
                "nom": "Outil E2E",
                "categorie": "Tests",
                "categorie_inventaire": "plugin",
                "description": "",
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            db = get_db()
            row = db.execute(
                "SELECT id, categorie_inventaire FROM logiciels WHERE nom = ?",
                ("Outil E2E",),
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["categorie_inventaire"], "plugin")
            logiciel_id = row["id"]

        response = self.client.post(
            f"/admin/logiciels/{logiciel_id}/edit",
            data={
                "nom": "Outil E2E",
                "categorie": "Tests",
                "categorie_inventaire": "addon",
                "actif": "1",
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT categorie_inventaire FROM logiciels WHERE id = ?",
                    (logiciel_id,),
                ).fetchone()["categorie_inventaire"],
                "addon",
            )

        # Une valeur inconnue retombe sur le mode automatique.
        self.client.post(
            f"/admin/logiciels/{logiciel_id}/edit",
            data={
                "nom": "Outil E2E",
                "categorie": "Tests",
                "categorie_inventaire": "doublon",
                "actif": "1",
            },
            follow_redirects=False,
        )
        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT categorie_inventaire FROM logiciels WHERE id = ?",
                    (logiciel_id,),
                ).fetchone()["categorie_inventaire"],
                "",
            )

    def test_anonyme_ne_peut_pas_modifier_le_catalogue(self):
        with app.app_context():
            db = get_db()
            logiciel_id = db.execute(
                "INSERT INTO logiciels (nom) VALUES ('Outil protege')"
            ).lastrowid
            db.commit()
        response = self.client.post(
            f"/admin/logiciels/{logiciel_id}/edit",
            data={"nom": "Outil protege", "categorie_inventaire": "plugin"},
            follow_redirects=False,
        )
        self.assertIn(response.status_code, (302, 401, 403))
        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT categorie_inventaire FROM logiciels WHERE id = ?",
                    (logiciel_id,),
                ).fetchone()["categorie_inventaire"],
                "",
            )


if __name__ == "__main__":
    unittest.main()
