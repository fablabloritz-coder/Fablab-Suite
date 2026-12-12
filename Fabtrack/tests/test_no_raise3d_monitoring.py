"""Non-régression : plus de surveillance réseau Raise3D dans Fabtrack.

Les machines Raise3D restent dans l'inventaire physique, mais l'application
n'expose plus de capability, de widget, de route ni de notification liés à
l'API réseau des imprimantes.
"""
import json
import os
import shutil
import tempfile
import unittest

import models


class NoRaise3dMonitoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-no-raise3d-")

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()

        db = models.get_db()
        try:
            type_id = db.execute(
                "INSERT INTO types_activite (nom, actif) VALUES ('Impression 3D', 1)"
            ).lastrowid
            db.execute(
                """INSERT INTO machines
                   (nom, type_activite_id, marque, statut, raison_reparation, actif)
                   VALUES ('Raise 3D Pro 2', ?, 'Raise3D', 'en_reparation',
                           'Entretien planifié', 1)""",
                (type_id,),
            )
            db.commit()
        finally:
            db.close()

        import app as app_module
        app_module.app.config["TESTING"] = True
        app_module._db_initialized = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_manifest_has_no_raise3d_capability_or_widget(self):
        response = self.client.get("/api/fabsuite/manifest")
        self.assertEqual(response.status_code, 200)
        manifest = json.loads(response.get_data(as_text=True))

        self.assertNotIn("x-raise3d", manifest["capabilities"])
        widget_ids = {widget["id"] for widget in manifest["widgets"]}
        self.assertNotIn("raise3d-status", widget_ids)

    def test_raise3d_network_route_is_gone(self):
        response = self.client.get("/api/raise3d/status")
        self.assertEqual(response.status_code, 404)

    def test_notifications_do_not_include_raise3d_network_alerts(self):
        response = self.client.get("/api/fabsuite/notifications")
        self.assertEqual(response.status_code, 200)
        notifications = json.loads(response.get_data(as_text=True))["notifications"]

        raise3d_ids = [
            notif for notif in notifications
            if str(notif.get("id", "")).startswith("raise3d-")
            or notif.get("link") == "/api/raise3d/status"
        ]
        self.assertEqual(raise3d_ids, [])
        self.assertNotIn(
            "Authentification échouée",
            json.dumps(notifications, ensure_ascii=False),
        )

        # La machine reste dans l'inventaire : son alerte de réparation est
        # légitime et ne doit pas être confondue avec la surveillance réseau.
        machine_alerts = [
            notif for notif in notifications
            if str(notif.get("id", "")).startswith("machine-")
            and "Raise 3D Pro 2" in notif.get("title", "")
        ]
        self.assertEqual(len(machine_alerts), 1)


if __name__ == "__main__":
    unittest.main()
