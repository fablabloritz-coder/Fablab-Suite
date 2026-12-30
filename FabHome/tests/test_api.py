"""Tests FabHome : accueil, profils et endpoints de base.

La base SQLite est redirigee vers un dossier temporaire via FABHOME_DB /
FABHOME_DATA avant l'import de `models` puis de `app`.
"""

import io
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)


class FabHomeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-tests-")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome_test.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        # Les ecritures de configuration sont reservees a l'administration.
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

    def test_accueil_repond(self):
        reponse = self.client.get("/")
        self.assertEqual(reponse.status_code, 200)

    def test_profils_liste_et_profil_courant(self):
        reponse = self.client.get("/api/profiles")
        self.assertEqual(reponse.status_code, 200)

        donnees = reponse.get_json()
        self.assertIn("profiles", donnees)
        self.assertIn("current", donnees)
        self.assertGreaterEqual(len(donnees["profiles"]), 1)

    def test_creation_renommage_suppression_profil(self):
        creation = self.client.post("/api/profiles", json={"name": "Atelier"})
        self.assertEqual(creation.status_code, 201)
        profil_id = creation.get_json()["id"]

        noms = [p["name"] for p in self.client.get("/api/profiles").get_json()["profiles"]]
        self.assertIn("Atelier", noms)

        renommage = self.client.put(f"/api/profiles/{profil_id}", json={"name": "Atelier 2"})
        self.assertEqual(renommage.status_code, 200)
        self.assertTrue(renommage.get_json()["ok"])

        suppression = self.client.delete(f"/api/profiles/{profil_id}")
        self.assertEqual(suppression.status_code, 200)

    def test_creation_profil_sans_nom_refusee(self):
        reponse = self.client.post("/api/profiles", json={"name": "   "})
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("error", reponse.get_json())

    def test_creation_profil_doublon_renvoie_409_sans_trace(self):
        premier = self.client.post("/api/profiles", json={"name": "Doublon 409"})
        self.assertEqual(premier.status_code, 201)
        try:
            second = self.client.post(
                "/api/profiles", json={"name": "  doublon 409  "})
            self.assertEqual(second.status_code, 409)
            corps = second.get_json()
            self.assertIn("existe déjà", corps["error"])
            self.assertIn("L'ambiance", corps["error"])
            self.assertNotIn("UNIQUE", second.get_data(as_text=True))
            self.assertNotIn("traceback", second.get_data(as_text=True).lower())

            existence = {
                p["name"]: p["id"]
                for p in self.client.get("/api/profiles").get_json()["profiles"]
            }
            autre = self.models.create_profile("Autre 409")
            try:
                renommage = self.client.put(
                    f"/api/profiles/{autre}",
                    json={"name": "doublon 409"})
                self.assertEqual(renommage.status_code, 409)
                self.assertIn("existe déjà", renommage.get_json()["error"])
                self.assertIn("Doublon 409", existence)
            finally:
                self.models.delete_profile(autre)
        finally:
            profil = next(
                (p for p in self.models.get_profiles()
                 if p["name"] == "Doublon 409"), None)
            if profil:
                self.models.delete_profile(profil["id"])

    def test_profils_json_malforme_et_identifiant_invalide(self):
        for methode, url in (
            ("post", "/api/profiles"),
            ("put", "/api/profiles/1"),
            ("post", "/api/profiles/switch"),
            ("put", "/api/theme"),
            ("put", "/api/settings"),
        ):
            with self.subTest(url=url, methode=methode):
                reponse = getattr(self.client, methode)(
                    url, data="{bad", content_type="application/json")
                self.assertEqual(reponse.status_code, 400)
                self.assertIn("JSON invalide", reponse.get_json()["error"])

        absent = self.client.put(
            "/api/profiles/999999", json={"name": "Fantôme"})
        self.assertEqual(absent.status_code, 404)
        self.assertIn("introuvable", absent.get_json()["error"])
        suppression = self.client.delete("/api/profiles/999999")
        self.assertEqual(suppression.status_code, 404)
        self.assertIn("introuvable", suppression.get_json()["error"])
        changement = self.client.post(
            "/api/profiles/switch", json={"profile_id": "abc"})
        self.assertEqual(changement.status_code, 404)

    def test_suppression_du_profil_par_defaut_refusee(self):
        reponse = self.client.delete("/api/profiles/1")
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Impossible", reponse.get_json()["error"])

    # ── Usage courant sans connexion ──────────────────────────────
    # L'administration ne doit jamais bloquer la consultation du dashboard.
    def test_dashboard_accessible_sans_connexion(self):
        client = self.app.test_client()
        reponse = client.get("/tableau-de-bord")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("FabHome", reponse.get_data(as_text=True))

    def test_lectures_et_changement_de_profil_sans_connexion(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/api/profiles").status_code, 200)

        changement = client.post("/api/profiles/switch", json={"profile_id": 1})
        self.assertEqual(changement.status_code, 200)
        self.assertTrue(changement.get_json()["ok"])

    def test_ecriture_de_configuration_refusee_sans_connexion(self):
        client = self.app.test_client()
        reponse = client.post("/api/profiles", json={"name": "Sans compte"})
        self.assertEqual(reponse.status_code, 401)

    def test_sante_de_l_application(self):
        reponse = self.client.get("/api/health")
        self.assertEqual(reponse.status_code, 200)

    def test_favicon_rejette_les_urls_non_http(self):
        reponse = self.client.get("/api/favicon?url=file:///etc/passwd")
        self.assertEqual(reponse.status_code, 400)

    def test_favicon_retourne_l_icone_declaree(self):
        payload = b'<link rel="icon" href="/static/favicon.png" sizes="32x32">'
        response = MagicMock()
        response.__enter__.return_value.geturl.return_value = 'https://example.test/'
        response.__enter__.return_value.read.return_value = payload
        with patch('routes.favicon.urlopen', return_value=response), \
                patch('routes.api_utils.outbound.url_error', return_value=None):
            reponse = self.client.get('/api/favicon?url=https://example.test')

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(
            reponse.get_json()['icon'],
            'https://example.test/static/favicon.png',
        )

    def test_get_groups_ne_charge_que_les_liens_de_la_page(self):
        page2 = self.models.create_page('Page liens', profile_id=1)
        groupe1 = self.models.create_group('Groupe page 1', page_id=1)
        groupe2 = self.models.create_group('Groupe page 2', page_id=page2)
        lien1 = self.models.create_link(
            groupe1, 'Lien page 1', 'https://example.test/1')
        lien2 = self.models.create_link(
            groupe2, 'Lien page 2', 'https://example.test/2')
        try:
            ids = {
                lien['id']
                for groupe in self.models.get_groups(page_id=1)
                for lien in groupe['links']
            }
            self.assertIn(lien1, ids)
            self.assertNotIn(lien2, ids)

            tous = {
                lien['id']
                for groupe in self.models.get_groups()
                for lien in groupe['links']
            }
            self.assertIn(lien1, tous)
            self.assertIn(lien2, tous)
        finally:
            self.models.delete_link(lien1)
            self.models.delete_link(lien2)
            self.models.delete_group(groupe1)
            self.models.delete_group(groupe2)
            self.models.delete_page(page2)

    def test_libelles_ambiances_dans_le_bandeau_et_la_modale(self):
        client = self.app.test_client()
        html = client.get("/tableau-de-bord").get_data(as_text=True)
        self.assertIn("Nouvelle ambiance", html)
        self.assertIn("Gérer les ambiances", html)
        self.assertNotIn("Nouveau profil", html)
        self.assertNotIn("Gérer les profils", html)
        with open(
            os.path.join(_APP_DIR, "static", "js", "app.js"),
            "r", encoding="utf-8",
        ) as handle:
            js = handle.read()
        self.assertIn("Gérer les ambiances", js)
        self.assertIn("Nom de l'ambiance", js)
        self.assertIn(r"Supprimer l\'ambiance", js)
        self.assertNotIn("Gérer les profils", js)
        self.assertNotIn("Nom du profil", js)
        self.assertNotIn("Supprimer le profil", js)

    def test_creation_profil_champs_non_textuels_ne_provoque_pas_500(self):
        creation = self.client.post(
            "/api/profiles",
            json={"name": "Profil chiffré", "icon": 123, "color": 456},
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        profil_id = creation.get_json()["id"]
        try:
            profil = self.models.get_profile(profil_id)
            self.assertIsNotNone(profil)
            self.assertEqual(profil["icon"], "123")
            self.assertEqual(profil["color"], "456")
        finally:
            self.models.delete_profile(profil_id)

    def test_upload_icone_puis_suppression(self):
        envoi = self.client.post(
            "/api/upload/icon",
            data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\ncontenu"), "icone.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(envoi.status_code, 201, envoi.data)
        url = envoi.get_json()["url"]
        self.assertTrue(url.startswith("/uploads/icons/"))

        icones = self.client.get("/api/icons").get_json()["icons"]
        self.assertIn(url, [icone["url"] for icone in icones])

        nom = url.rsplit("/", 1)[-1]
        suppression = self.client.delete(f"/api/icons/{nom}")
        self.assertEqual(suppression.status_code, 200, suppression.data)
        icones = self.client.get("/api/icons").get_json()["icons"]
        self.assertNotIn(url, [icone["url"] for icone in icones])

    def test_upload_icone_extension_refusee(self):
        envoi = self.client.post(
            "/api/upload/icon",
            data={"file": (io.BytesIO(b"<?php echo 1;"), "script.php")},
            content_type="multipart/form-data",
        )
        self.assertEqual(envoi.status_code, 400)
        self.assertIn("Format non supporté", envoi.get_json()["error"])

    def test_suppression_icone_traversante_refusee(self):
        app_path = os.path.join(_APP_DIR, "app.py")
        self.assertTrue(os.path.isfile(app_path))
        reponse = self.client.delete("/api/icons/..%2F..%2Fapp.py")
        self.assertEqual(reponse.status_code, 404)
        self.assertTrue(os.path.isfile(app_path))

    def test_manifeste_fabsuite(self):
        reponse = self.client.get("/api/fabsuite/manifest")
        self.assertEqual(reponse.status_code, 200)

        manifeste = reponse.get_json()
        self.assertEqual(manifeste.get("app"), "fabhome")
        self.assertIn("version", manifeste)


if __name__ == "__main__":
    unittest.main()
