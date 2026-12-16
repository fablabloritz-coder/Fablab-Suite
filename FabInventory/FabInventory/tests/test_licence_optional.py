"""Non-regression : une licence absente ne bloque aucun parcours.

Le cycle de vie des licences n'est pas gere : `is_licensed` et `license_type`
restent facultatifs. Ce module verrouille les quatre parcours qui pourraient
devenir bloquants si un champ de licence etait exige : import d'un scan,
mise a jour d'un master, page `/rapports` et exports CSV.
"""
import io
import json
import os
import re
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-licence-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from tests.access_support import enable_auto_access  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

enable_auto_access(app)


def _inventory_html(pc_name, scan_date, software):
    payload = {
        "pcName": pc_name,
        "date": scan_date,
        "software": [
            {
                "n": name,
                "v": version,
                "e": "",
                "d": scan_date,
                "s": 1,
                "src": "Registre",
            }
            for name, version in software
        ],
    }
    return (
        '<html><body><span class="label">OS</span><span>Windows 11</span>'
        '<script id="inventoryData" type="application/json">'
        f"{json.dumps(payload)}"
        "</script></body></html>"
    )


class LicenceOptionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
        login_admin(self.client)

    def _upload(self, html, filename="scan.html"):
        response = self.client.post(
            "/upload",
            data={"file": (io.BytesIO(html.encode("utf-8")), filename)},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _master_id(self, pc_name):
        with app.app_context():
            row = get_db().execute(
                "SELECT id FROM masters WHERE pc_name = ?", (pc_name,)
            ).fetchone()
            self.assertIsNotNone(row)
            return row["id"]

    def _update(self, master_id, html):
        verify = self.client.post(
            f"/master/{master_id}/update",
            data={"file": (io.BytesIO(html.encode("utf-8")), "maj.html")},
            content_type="multipart/form-data",
        )
        self.assertEqual(verify.status_code, 200)
        match = re.search(
            r'name="confirm_token" value="([0-9a-f]+)"',
            verify.get_data(as_text=True),
        )
        self.assertIsNotNone(
            match, "la confirmation de mise a jour doit proposer un jeton"
        )
        confirmed = self.client.post(
            f"/master/{master_id}/update",
            data={"confirm_token": match.group(1)},
        )
        self.assertEqual(confirmed.status_code, 302)
        return confirmed

    def _csv(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.mimetype)
        return response.data.decode("utf-8-sig").strip().splitlines()

    # ── import et mise a jour ────────────────────────────────────────────────

    def test_import_puis_mise_a_jour_sans_aucune_licence(self):
        """Un scan sans drapeau ni type de licence s'importe et se met a jour."""
        self._upload(
            _inventory_html("PC-LIC", "28/11/2026 10:00", [("Firefox", "128")])
        )
        master_id = self._master_id("PC-LIC")

        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM snapshots").fetchone()["c"], 1
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM software_flags").fetchone()["c"],
                0,
            )

        self._update(
            master_id,
            _inventory_html("PC-LIC", "29/11/2026 11:00", [("Firefox", "129")]),
        )

        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) AS c FROM snapshots WHERE master_id = ?",
                    (master_id,),
                ).fetchone()["c"],
                2,
            )
            latest = db.execute(
                "SELECT software_json FROM latest_snapshots WHERE master_id = ?",
                (master_id,),
            ).fetchone()
            self.assertIn("129", latest["software_json"])
            # La mise a jour ne cree pas de licence implicite.
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM software_flags").fetchone()["c"],
                0,
            )

    # ── rapports et exports ──────────────────────────────────────────────────

    def test_rapports_et_exports_sans_type_de_licence(self):
        """Sans licence, puis avec un type vide, rapports et CSV restent servis."""
        self._upload(
            _inventory_html("PC-LIC", "28/11/2026 10:00", [("Firefox", "128")])
        )
        master_id = self._master_id("PC-LIC")

        # Aucune licence declaree : la page et les deux exports restent disponibles.
        body = self.client.get("/rapports").get_data(as_text=True)
        self.assertIn("Aucun logiciel marqué sous licence", body)
        self.assertEqual(len(self._csv("/rapports/export/licences.csv")), 1)
        self.assertEqual(len(self._csv("/rapports/export/importants.csv")), 1)

        # Logiciel marque sous licence, mais type absent : l'API l'accepte.
        flagged = self.client.post(
            "/api/flag",
            json={
                "master_id": master_id,
                "name": "Firefox",
                "important": 1,
                "is_licensed": 1,
            },
        )
        self.assertEqual(flagged.status_code, 200)

        body = self.client.get("/rapports").get_data(as_text=True)
        self.assertIn("Firefox", body)
        self.assertIn("Sans information (1 master)", body)

        licences = [line for line in self._csv("/rapports/export/licences.csv")[1:] if "Firefox" in line]
        self.assertEqual(len(licences), 1)
        cells = licences[0].split(";")
        self.assertEqual(cells[1], "PC-LIC")
        self.assertEqual(cells[2], "Firefox")
        self.assertEqual(cells[3], "")
        self.assertEqual(cells[4], "oui")

        importants = [line for line in self._csv("/rapports/export/importants.csv")[1:] if "Firefox" in line]
        self.assertEqual(len(importants), 1)
        cells = importants[0].split(";")
        self.assertEqual(cells[1], "PC-LIC")
        self.assertEqual(cells[2], "Firefox")
        self.assertEqual(cells[6], "oui")
        self.assertEqual(cells[7], "")


if __name__ == "__main__":
    unittest.main()
