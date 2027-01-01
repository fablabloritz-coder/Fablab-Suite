"""Garde admin des réglages FabBoard : preuve exhaustive route par route.

L'affichage TV reste public. Toutes les autres pages et API (slides, widgets,
réglages, rotation, couleurs, médias, sources, cache, menu de la semaine via la
politique d'accès) exigent une session admin de la suite avec le rôle admin.
"""
import datetime
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402

with mock.patch("sync_worker.start_sync_worker", return_value=None), \
     mock.patch("sync_worker.stop_sync_worker", return_value=None):
    import app as app_module  # noqa: E402

from admin_guard import PUBLIC_ENDPOINTS, is_public_endpoint  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from access_support import enable_auto_access  # noqa: E402


def _chemin(rule):
    """Construit un chemin concret pour une règle Flask paramétrée."""
    def remplacer(match):
        texte = match.group(0)
        if "int:" in texte:
            return "1"
        if "filename" in texte:
            return "x.png"
        if "source_type" in texte:
            return "fabtrack"
        if "code" in texte:
            return "compteurs"
        return "x"

    return re.sub(r"<[^>]+>", remplacer, rule.rule)


class AdminOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-admin-only-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "fabboard.db")
        models.init_db()
        models.migrate_db()
        cls.app = app_module.app
        cls.app.config["TESTING"] = True
        app_module._db_initialized = True
        enable_auto_access(cls.app)

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _client(self, *, logged_in=False, role=None):
        client = self.app.test_client()
        if logged_in:
            with client.session_transaction() as session:
                session["admin_logged_in"] = True
                session["admin_username"] = "admin"
                if role is not None:
                    session["admin_role"] = role
        return client

    def _routes_de_reglages(self):
        """Règles et méthodes qui ne sont pas publiques (hors statiques)."""
        for rule in self.app.url_map.iter_rules():
            endpoint = rule.endpoint
            if endpoint == "static" or is_public_endpoint(endpoint):
                continue
            methodes = sorted(rule.methods - {"HEAD", "OPTIONS"})
            for methode in methodes:
                yield rule, endpoint, methode

    def _est_api(self, chemin):
        return "/api/" in chemin or chemin.endswith("/api")

    def test_toutes_les_routes_de_reglages_portent_la_garde_admin(self):
        for rule, endpoint, _methode in self._routes_de_reglages():
            with self.subTest(endpoint=endpoint, chemin=rule.rule):
                vue = self.app.view_functions[endpoint]
                self.assertTrue(
                    getattr(vue, "fabsuite_admin_required", False),
                    f"{endpoint} n'est pas derrière admin_required",
                )

    def test_chaque_route_de_reglages_refusee_anonymement(self):
        anonyme = self._client()
        for rule, endpoint, methode in self._routes_de_reglages():
            chemin = _chemin(rule)
            with self.subTest(endpoint=endpoint, methode=methode, chemin=chemin):
                reponse = anonyme.open(chemin, method=methode, json={})
                if self._est_api(chemin):
                    self.assertEqual(reponse.status_code, 401, chemin)
                    self.assertIn("error", reponse.get_json())
                else:
                    self.assertEqual(reponse.status_code, 302, chemin)
                    self.assertIn("/admin/login", reponse.headers["Location"])

    def test_page_de_reglages_anonyme_conserve_la_destination_demandee(self):
        """Un lien profond (/parametres?...) survit jusqu'a la connexion."""
        from urllib.parse import parse_qs, urlparse

        anonyme = self._client()
        for chemin in (
            "/parametres",
            "/parametres?onglet=widgets",
            "/slides",
            "/medias",
            "/test-api",
        ):
            with self.subTest(chemin=chemin):
                reponse = anonyme.get(chemin)
                self.assertEqual(reponse.status_code, 302)
                location = reponse.headers["Location"]
                self.assertIn("/admin/login", location)
                cible = parse_qs(urlparse(location).query).get("next", [""])[0]
                self.assertEqual(cible, chemin)

    def test_chaque_route_de_reglages_refusee_role_non_admin(self):
        staff = self._client(logged_in=True, role="staff")
        for rule, endpoint, methode in self._routes_de_reglages():
            chemin = _chemin(rule)
            with self.subTest(endpoint=endpoint, methode=methode, chemin=chemin):
                reponse = staff.open(chemin, method=methode, json={})
                self.assertEqual(reponse.status_code, 403, chemin)
                if self._est_api(chemin):
                    self.assertIn("error", reponse.get_json())
                else:
                    self.assertIn("Accès refusé", reponse.get_data(as_text=True))

    def test_chaque_route_de_reglages_refusee_sans_role(self):
        sans_role = self._client(logged_in=True)
        for rule, endpoint, methode in self._routes_de_reglages():
            if endpoint.startswith("fabsuite_admin.") or endpoint.startswith("oidc_sso."):
                continue
            chemin = _chemin(rule)
            with self.subTest(endpoint=endpoint, chemin=chemin):
                reponse = sans_role.open(chemin, method=methode, json={})
                self.assertEqual(reponse.status_code, 403, chemin)

    def test_les_routes_publiques_sont_bien_declarees(self):
        self.assertNotIn("api_dashboard.get_parametres", PUBLIC_ENDPOINTS)
        self.assertNotIn("api_dashboard.update_parametre", PUBLIC_ENDPOINTS)
        self.assertNotIn("api_dashboard.update_theme_config", PUBLIC_ENDPOINTS)
        self.assertNotIn("api_slides.get_slides", PUBLIC_ENDPOINTS)
        self.assertNotIn("api_sources.get_sources", PUBLIC_ENDPOINTS)
        self.assertIn("api_dashboard.display_config", PUBLIC_ENDPOINTS)
        self.assertIn("api_slides.display_slides", PUBLIC_ENDPOINTS)
        self.assertIn("api_slides.render_widget", PUBLIC_ENDPOINTS)
        self.assertIn("api_pretgo.pretgo_menus", PUBLIC_ENDPOINTS)
        for endpoint in PUBLIC_ENDPOINTS:
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.app.view_functions)
                self.assertTrue(is_public_endpoint(endpoint))

    def test_configuration_d_affichage_minimale_sans_compte(self):
        db = models.get_db()
        try:
            db.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)",
                ("refresh_interval", "45"),
            )
            db.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)",
                ("secret_interne", "ne-doit-pas-sortir"),
            )
            db.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) VALUES (?, ?)",
                ("ecran_1_orientation", "portrait"),
            )
            db.commit()
        finally:
            db.close()

        anonyme = self._client()
        config = anonyme.get("/api/display/config")
        self.assertEqual(config.status_code, 200)
        donnees = config.get_json()
        self.assertEqual(donnees.get("refresh_interval"), "45")
        self.assertEqual(donnees.get("ecran_1_orientation"), "portrait")
        self.assertNotIn("secret_interne", donnees)

        complet = anonyme.get("/api/parametres")
        self.assertEqual(complet.status_code, 401)
        self.assertNotIn("ne-doit-pas-sortir", complet.get_data(as_text=True))

        admin = self._client(logged_in=True, role="admin")
        tous = admin.get("/api/parametres")
        self.assertEqual(tous.status_code, 200)
        self.assertEqual(tous.get_json().get("secret_interne"), "ne-doit-pas-sortir")

    def test_widget_data_public_ne_divulgue_ni_nom_ni_identifiants(self):
        db = models.get_db()
        try:
            curseur = db.execute(
                "INSERT INTO sources (nom, type, url, credentials_json, "
                "sync_interval_sec, actif) VALUES (?, ?, ?, ?, 30, 1)",
                (
                    "Source Interne",
                    "fabtrack",
                    "http://secret-host:5555",
                    '{"token": "jeton-tres-secret"}',
                ),
            )
            source_id = curseur.lastrowid
            expires = (datetime.datetime.now() + datetime.timedelta(hours=1)).isoformat()
            db.execute(
                "INSERT OR REPLACE INTO sources_cache "
                "(source_id, data_json, fetched_at, expires_at) VALUES (?, ?, ?, ?)",
                (source_id, '{"total_interventions": 3}', expires, expires),
            )
            db.commit()
        finally:
            db.close()

        reponse = self._client().get(f"/api/widget-data/{source_id}")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        texte = reponse.get_data(as_text=True)
        self.assertNotIn("Source Interne", texte)
        self.assertNotIn("secret-host", texte)
        self.assertNotIn("jeton-tres-secret", texte)
        corps = reponse.get_json()
        self.assertTrue(corps["success"])
        self.assertNotIn("source_nom", corps)
        self.assertNotIn("credentials_json", corps)
        self.assertEqual(corps["data"], {"total_interventions": 3})

    def test_dashboard_data_masque_le_detail_d_erreur_source(self):
        db = models.get_db()
        try:
            db.execute("DELETE FROM sources WHERE type = 'fabtrack'")
            db.execute(
                "INSERT INTO sources (nom, type, url, credentials_json, "
                "sync_interval_sec, actif) VALUES (?, ?, ?, '{}', 30, 1)",
                ("Fabtrack", "fabtrack", "http://secret-host:5555"),
            )
            db.commit()
        finally:
            db.close()

        with mock.patch(
            "routes.api_sources._extract_fabtrack_payload",
            return_value=(None, "Erreur interne /srv/app/secret.py http://secret-host"),
        ):
            reponse = self._client().get("/api/dashboard/data")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        corps = reponse.get_json()
        self.assertEqual(corps["fabtrack_error"], "FabTrack indisponible")
        self.assertNotIn("/srv/app", reponse.get_data(as_text=True))

    def test_session_partagee_admin_local_ouvre_les_reglages(self):
        """Le cookie commun d'un admin local de la suite donne le rôle admin."""
        partage = self._client()
        with partage.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["fabsuite_shared_admin"] = "fabhome"
        reponse = partage.get("/api/parametres")
        self.assertEqual(reponse.status_code, 200)
        # Une navigation (non-fond) persiste le rôle dans le cookie local.
        self.assertEqual(partage.get("/slides").status_code, 200)
        with partage.session_transaction() as session:
            self.assertEqual(session.get("admin_role"), "admin")

    def test_marqueur_partage_seul_n_ouvre_rien(self):
        """Sans session admin authentifiée, le marqueur partagé ne suffit pas."""
        intrus = self._client()
        with intrus.session_transaction() as session:
            session["fabsuite_shared_admin"] = "fabhome"
        self.assertEqual(intrus.get("/api/parametres").status_code, 401)
        self.assertEqual(intrus.get("/parametres").status_code, 302)

    def test_admin_lit_et_modifie_les_reglages(self):
        admin = self._client(logged_in=True, role="admin")
        for chemin in ("/slides", "/parametres", "/medias", "/test-api"):
            self.assertEqual(admin.get(chemin).status_code, 200, chemin)
        for chemin in ("/api/slides", "/api/layouts", "/api/widgets",
                       "/api/medias", "/api/sources", "/api/sources/types",
                       "/api/parametres"):
            self.assertEqual(admin.get(chemin).status_code, 200, chemin)
        with mock.patch("sync_worker.start_sync_worker", return_value=None):
            self.assertEqual(admin.get("/api/worker/status").status_code, 200)
        self.assertEqual(
            admin.put("/api/theme", json={"mode": "dark"}).status_code, 200
        )


if __name__ == "__main__":
    unittest.main()
