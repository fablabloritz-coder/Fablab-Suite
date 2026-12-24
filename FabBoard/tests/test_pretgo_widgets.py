"""Tests des widgets FabBoard « Tournée du jour » et « Menu de la semaine ».

Le proxy PretGo est remplacé par un faux client : aucun appel réseau, aucune
connexion Pronote. Les tests couvrent le registre, le rendu des templates, le
filtrage défensif de la semaine, le repli sur une donnée en cache, PretGo
indisponible et un jeton refusé.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import models  # noqa: E402


TOURNEE = {
    "date": "2026-12-07",
    "at": "10:30",
    "sort_mode": "salle",
    "count": 2,
    "total": 4,
    "truncated": True,
    "tournee_count": 2,
    "stops": [
        {
            "start": "10:15",
            "end": "11:10",
            "room": "L120",
            "students": [
                {
                    "name": "DUPONT Marie",
                    "class": "506",
                    "materiel": ["Calculatrice"],
                    "status": "en_cours",
                }
            ],
        }
    ],
    "pause": [],
    "eps": [],
    "personnel": [],
    "no_course": [],
    "unresolved": [],
    "pronote_requests": 7,
}


JOUR_FIGE = date(2026, 12, 7)  # lundi


class DateFixe(date):
    @classmethod
    def today(cls):
        return cls(JOUR_FIGE.year, JOUR_FIGE.month, JOUR_FIGE.day)


def _monday(value=None):
    value = value or JOUR_FIGE
    return value - timedelta(days=value.weekday())


class PretGoWidgetTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabboard-pretgo-")
        cls._orig_db_path = getattr(models, "DB_PATH", None)
        models.DB_PATH = os.path.join(cls._tmpdir, "test.db")
        models.init_db()
        models.migrate_db()

        with mock.patch("sync_worker.start_sync_worker", return_value=None), \
             mock.patch("sync_worker.stop_sync_worker", return_value=None):
            import app as app_module
            app_module.app.config.update(
                TESTING=True,
                PRETGO_URL="http://pretgo.test:5000",
                PRETGO_API_TOKEN="jeton-test",
            )
            app_module._db_initialized = True
            from access_support import enable_auto_access
            enable_auto_access(app_module.app)
            cls.client = app_module.app.test_client()
        with cls.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "admin"
            session["admin_role"] = "admin"

        from routes import api_pretgo
        cls.api_pretgo = api_pretgo

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_path is not None:
            models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        self.api_pretgo.clear_pretgo_cache()
        env_patcher = mock.patch.dict(
            os.environ,
            {
                "FABSUITE_PRONOTE_ENABLED": "1",
                "FABSUITE_MENU_SEMAINE_ENABLED": "1",
            },
        )
        env_patcher.start()
        self.addCleanup(env_patcher.stop)
        patcher = mock.patch.object(self.api_pretgo, 'date', DateFixe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_token_only_warns_at_startup(self):
        fake_app = mock.Mock()
        fake_app.config = {"PRETGO_API_TOKEN": ""}
        fake_app.logger = mock.Mock()

        emitted = self.api_pretgo.warn_if_token_missing(fake_app)

        self.assertTrue(emitted)
        fake_app.logger.warning.assert_called_once()
        message = fake_app.logger.warning.call_args.args[0]
        self.assertIn("indisponibles", message)
        self.assertIn("PRETGO_API_TOKEN", message)

    def test_present_token_does_not_warn(self):
        fake_app = mock.Mock()
        fake_app.config = {"PRETGO_API_TOKEN": "jeton-present"}
        fake_app.logger = mock.Mock()

        emitted = self.api_pretgo.warn_if_token_missing(fake_app)

        self.assertFalse(emitted)
        fake_app.logger.warning.assert_not_called()

    # ── Helpers ───────────────────────────────────────────────
    def _get(self, path, expected=200):
        response = self.client.get(path)
        self.assertEqual(response.status_code, expected, response.data)
        return json.loads(response.data.decode("utf-8"))

    def _render(self, code, config=None):
        response = self.client.post(
            f"/api/widgets/{code}/render",
            json={"config": config or {}, "widget_id": "test-" + code},
        )
        self.assertEqual(response.status_code, 200, response.data)
        body = response.get_json()
        self.assertTrue(body["success"], body)
        return body["html"]

    def _patch_client(self, *, tournee=None, menus=None):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_FRESH

        class FakeClient:
            def __init__(self):
                self.calls = []

            def get_tournee(self, **kwargs):
                self.calls.append(("tournee", kwargs))
                return tournee or PretGoResult(STATE_FRESH, TOURNEE)

            def get_menus(self):
                self.calls.append(("menus", {}))
                return menus

        fake = FakeClient()
        patcher = mock.patch.object(
            self.api_pretgo, "_get_client", return_value=fake
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    # ── Registre ──────────────────────────────────────────────
    def test_les_deux_widgets_sont_dans_le_registre(self):
        conn = models.get_db()
        try:
            rows = conn.execute(
                "SELECT code, nom, categorie FROM widgets_disponibles "
                "WHERE code IN ('pretgo_tournee', 'pretgo_menus') ORDER BY code"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual([row["code"] for row in rows], ["pretgo_menus", "pretgo_tournee"])
        for row in rows:
            self.assertEqual(row["categorie"], "pretgo")
            self.assertTrue(row["nom"])

    def test_migration_ajoute_les_widgets_sur_une_base_existante(self):
        conn = models.get_db()
        try:
            conn.execute(
                "DELETE FROM widgets_disponibles WHERE code IN ('pretgo_tournee', 'pretgo_menus')"
            )
            conn.commit()
        finally:
            conn.close()

        models.migrate_db()

        conn = models.get_db()
        try:
            total = conn.execute(
                "SELECT COUNT(*) AS c FROM widgets_disponibles "
                "WHERE code IN ('pretgo_tournee', 'pretgo_menus')"
            ).fetchone()["c"]
        finally:
            conn.close()
        self.assertEqual(total, 2)

    def test_migration_idempotente(self):
        models.migrate_db()
        models.migrate_db()
        conn = models.get_db()
        try:
            total = conn.execute(
                "SELECT COUNT(*) AS c FROM widgets_disponibles "
                "WHERE code IN ('pretgo_tournee', 'pretgo_menus')"
            ).fetchone()["c"]
        finally:
            conn.close()
        self.assertEqual(total, 2)

    def test_api_widgets_les_expose(self):
        body = self.client.get("/api/widgets").get_json()
        codes = {widget["code"] for widget in body["data"]}
        self.assertIn("pretgo_tournee", codes)
        self.assertIn("pretgo_menus", codes)

    # ── Intégration Pronote coupée par défaut ─────────────────
    def test_menu_reste_masque_sans_son_drapeau_meme_pronote_reactive(self):
        with mock.patch.dict(
            os.environ,
            {"FABSUITE_PRONOTE_ENABLED": "1", "FABSUITE_MENU_SEMAINE_ENABLED": "0"},
        ):
            codes = {
                widget["code"]
                for widget in self.client.get("/api/widgets").get_json()["data"]
            }
            self.assertIn("pretgo_tournee", codes)
            self.assertNotIn("pretgo_menus", codes)
            response = self.client.post(
                "/api/widgets/pretgo_menus/render", json={"config": {}}
            )
            self.assertEqual(response.status_code, 404)
            with mock.patch.object(self.api_pretgo, "_get_client") as client:
                response = self.client.get("/api/pretgo/menus")
                self.assertEqual(response.status_code, 503)
                body = response.get_json()
                self.assertEqual(body["code"], "feature_disabled")
                self.assertIsNone(body["data"])
                client.assert_not_called()

    def test_slide_avec_menu_conserve_les_donnees_et_masque_le_widget(self):
        conn = models.get_db()
        try:
            layout = conn.execute(
                "SELECT id FROM layouts WHERE code = 'grid_3x1'"
            ).fetchone()
            menu = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'pretgo_menus'"
            ).fetchone()
            horloge = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'horloge'"
            ).fetchone()
            meteo = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'meteo'"
            ).fetchone()
            cur = conn.execute(
                "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif) "
                "VALUES ('Test menu au milieu', ?, 97, 30, 0)",
                (layout["id"],),
            )
            slide_id = cur.lastrowid
            for pos, wid in ((0, horloge), (1, menu), (2, meteo)):
                conn.execute(
                    "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
                    "VALUES (?, ?, ?, '{}')",
                    (slide_id, wid["id"], pos),
                )
            conn.commit()
        finally:
            conn.close()
        try:
            with mock.patch.dict(
                os.environ,
                {"FABSUITE_PRONOTE_ENABLED": "0"},
            ):
                slide = self.client.get(f"/api/slides/{slide_id}").get_json()["data"]
                self.assertEqual(
                    [w["widget_code"] for w in slide["widgets"]],
                    ["horloge", "meteo"],
                )
            conn = models.get_db()
            try:
                stored = conn.execute(
                    "SELECT COUNT(*) AS c FROM slide_widgets WHERE slide_id = ?",
                    (slide_id,),
                ).fetchone()["c"]
            finally:
                conn.close()
            self.assertEqual(stored, 3)
        finally:
            conn = models.get_db()
            try:
                conn.execute(
                    "DELETE FROM slide_widgets WHERE slide_id = ?", (slide_id,)
                )
                conn.execute("DELETE FROM slides WHERE id = ?", (slide_id,))
                conn.commit()
            finally:
                conn.close()

    def test_tableau_compacte_sans_case_vide(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "static" / "js" / "dashboard.js"
        ).read_text(encoding="utf-8")
        self.assertIn("function widgetsVisiblesOrdonnes(slide)", source)
        self.assertIn("grille.slice(0, widgetsVisibles.length)", source)
        self.assertIn("function etendreDerniereCase(cases, totalCols, totalRows)", source)
        self.assertNotIn("slide.widgets.find(w => w.position === index)", source)
        self.assertIn("widgetsVisiblesOrdonnes(slide).forEach((w, index)", source)
        slides = (
            Path(__file__).resolve().parents[1]
            / "static" / "js" / "slides.js"
        ).read_text(encoding="utf-8")
        self.assertIn("function etendreDerniereCasePreview(", slides)
        self.assertIn("casesPreview.map(({pos, widget}, index)", slides)
        self.assertNotIn("slideWidgets.find(w => w.position === index)", slides)

    def test_drapeau_menu_transmis_par_docker_compose_et_documente(self):
        racine = Path(__file__).resolve().parents[2]
        for rel in ("docker-compose.yml", "FabBoard/docker-compose.yml"):
            compose = (racine / rel).read_text(encoding="utf-8")
            self.assertIn(
                "FABSUITE_MENU_SEMAINE_ENABLED: ${FABSUITE_MENU_SEMAINE_ENABLED:-0}",
                compose,
            )
        for rel in ("FabBoard/README.md", "README.md", "docs/APPLICATIONS.md",
                    "docs/MENUS_SOURCES_PRETGO.md", "fabsuite-ubuntu.env.example"):
            self.assertIn(
                "FABSUITE_MENU_SEMAINE_ENABLED",
                (racine / rel).read_text(encoding="utf-8"),
            )

    def test_coupe_par_defaut_masque_widgets_et_bloque_api(self):
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
            codes = {
                widget["code"]
                for widget in self.client.get("/api/widgets").get_json()["data"]
            }
            self.assertNotIn("pretgo_tournee", codes)
            self.assertNotIn("pretgo_menus", codes)

            for code in ("pretgo_tournee", "pretgo_menus"):
                response = self.client.post(
                    f"/api/widgets/{code}/render", json={"config": {}}
                )
                self.assertEqual(response.status_code, 404)

            with mock.patch.object(self.api_pretgo, "_get_client") as client:
                for path in ("/api/pretgo/tournee", "/api/pretgo/menus"):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 503)
                    body = response.get_json()
                    self.assertEqual(body["code"], "feature_disabled")
                    self.assertIsNone(body["data"])
                client.assert_not_called()

            fake_app = mock.Mock()
            fake_app.config = {"PRETGO_API_TOKEN": ""}
            fake_app.logger = mock.Mock()
            self.assertFalse(self.api_pretgo.warn_if_token_missing(fake_app))
            fake_app.logger.warning.assert_not_called()

    def test_coupe_par_defaut_masque_widget_de_slide_sans_le_supprimer(self):
        conn = models.get_db()
        try:
            layout = conn.execute(
                "SELECT id FROM layouts ORDER BY id LIMIT 1"
            ).fetchone()
            widget_row = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'pretgo_menus'"
            ).fetchone()
            cur = conn.execute(
                "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif) "
                "VALUES ('Test Pronote', ?, 99, 30, 0)",
                (layout["id"],),
            )
            slide_id = cur.lastrowid
            conn.execute(
                "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
                "VALUES (?, ?, 0, '{}')",
                (slide_id, widget_row["id"]),
            )
            conn.commit()
        finally:
            conn.close()
        try:
            with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
                body = self.client.get(
                    f"/api/slides/{slide_id}"
                ).get_json()
                self.assertEqual(body["data"]["widgets"], [])
                liste = self.client.get(
                    "/api/slides?include_inactive=true"
                ).get_json()["data"]
                self.assertNotIn(slide_id, [slide["id"] for slide in liste])
            conn = models.get_db()
            try:
                stored = conn.execute(
                    "SELECT COUNT(*) AS c FROM slide_widgets WHERE slide_id = ?",
                    (slide_id,),
                ).fetchone()["c"]
            finally:
                conn.close()
            self.assertEqual(stored, 1)
        finally:
            conn = models.get_db()
            try:
                conn.execute(
                    "DELETE FROM slide_widgets WHERE slide_id = ?", (slide_id,)
                )
                conn.execute("DELETE FROM slides WHERE id = ?", (slide_id,))
                conn.commit()
            finally:
                conn.close()

    def test_mise_a_jour_slide_ne_plante_pas_avec_un_widget_masque(self):
        conn = models.get_db()
        try:
            layout = conn.execute(
                "SELECT id FROM layouts ORDER BY id LIMIT 1"
            ).fetchone()
            hidden = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'pretgo_menus'"
            ).fetchone()
            visible = conn.execute(
                "SELECT id FROM widgets_disponibles WHERE code = 'horloge'"
            ).fetchone()
            cur = conn.execute(
                "INSERT INTO slides (nom, layout_id, ordre, temps_affichage, actif) "
                "VALUES ('Test collision', ?, 98, 30, 0)",
                (layout["id"],),
            )
            slide_id = cur.lastrowid
            conn.execute(
                "INSERT INTO slide_widgets (slide_id, widget_id, position, config_json) "
                "VALUES (?, ?, 0, '{}')",
                (slide_id, hidden["id"]),
            )
            conn.commit()
        finally:
            conn.close()
        try:
            with self.client.session_transaction() as session:
                session["admin_logged_in"] = True
                session["admin_username"] = "admin"
                session["admin_role"] = "admin"
            with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
                response = self.client.put(
                    f"/api/slides/{slide_id}",
                    json={"widgets": [{"widget_id": visible["id"], "position": 0, "config": {}}]},
                )
                self.assertEqual(response.status_code, 200, response.data)
            conn = models.get_db()
            try:
                rows = conn.execute(
                    "SELECT sw.widget_id, sw.position, w.code "
                    "FROM slide_widgets sw JOIN widgets_disponibles w ON sw.widget_id = w.id "
                    "WHERE sw.slide_id = ? ORDER BY sw.position",
                    (slide_id,),
                ).fetchall()
            finally:
                conn.close()
            codes = [row["code"] for row in rows]
            self.assertIn("horloge", codes)
            self.assertIn("pretgo_menus", codes)
            positions = [row["position"] for row in rows]
            self.assertEqual(len(positions), len(set(positions)))
        finally:
            conn = models.get_db()
            try:
                conn.execute("DELETE FROM slide_widgets WHERE slide_id = ?", (slide_id,))
                conn.execute("DELETE FROM slides WHERE id = ?", (slide_id,))
                conn.commit()
            finally:
                conn.close()

    def test_demo_nutile_pas_de_slides_pour_les_widgets_masques(self):
        with mock.patch.dict(os.environ, {"FABSUITE_PRONOTE_ENABLED": "0"}):
            models.generate_demo_slides()
            conn = models.get_db()
            try:
                noms = [
                    row["nom"]
                    for row in conn.execute(
                        "SELECT nom FROM slides WHERE nom LIKE 'Demo %'"
                    ).fetchall()
                ]
                self.assertNotIn("Demo Menu de la semaine", noms)
                self.assertNotIn("Demo Tournée du jour", noms)
                widgets = models.get_all_widgets_disponibles()
                self.assertNotIn("pretgo_menus", [w["code"] for w in widgets])
                self.assertNotIn("pretgo_tournee", [w["code"] for w in widgets])
            finally:
                conn.execute(
                    "DELETE FROM slide_widgets WHERE slide_id IN "
                    "(SELECT id FROM slides WHERE nom LIKE 'Demo %')"
                )
                conn.execute("DELETE FROM slides WHERE nom LIKE 'Demo %'")
                conn.commit()
                conn.close()

    # ── Rendu des templates ───────────────────────────────────
    def test_render_tournee_contient_le_bandeau_partiel_et_l_horodatage(self):
        html = self._render(
            "pretgo_tournee",
            {
                "nombre_max_arrets": 4,
                "afficher_eleves": True,
                "tri": "salle",
                "intervalle_rafraichissement": 90,
            },
        )
        self.assertIn('data-widget-code="pretgo_tournee"', html)
        self.assertIn("Tournée du jour", html)
        self.assertIn("Sélection partielle", html)
        self.assertIn("Dernière récupération", html)
        self.assertIn("bi bi-signpost-split", html)
        self.assertIn("bi bi-check-circle", html)
        self.assertIn("/api/pretgo/tournee", html)
        self.assertNotIn("http://pretgo.test:5000", html)
        self.assertIn('"nombre_max_arrets": 4', html)
        self.assertIn('"tri": "salle"', html)
        self.assertIn('"intervalle_rafraichissement": 90', html)
        self.assertIn("student.nom_courant || student.name || 'Élève'", html)

    def test_render_menus_contient_midi_soir_et_les_options(self):
        html = self._render(
            "pretgo_menus",
            {
                "afficher_weekend": True,
                "afficher_allergenes": True,
                "afficher_labels": True,
                "intervalle_rafraichissement": 600,
            },
        )
        self.assertIn('data-widget-code="pretgo_menus"', html)
        self.assertIn("Menu de la semaine", html)
        self.assertIn("/api/pretgo/menus", html)
        self.assertIn("Midi", html)
        self.assertIn("Soir", html)
        self.assertIn("Allergène", html)
        self.assertIn("Label qualité", html)
        self.assertIn('"afficher_weekend": true', html)
        self.assertIn("container-type: inline-size", html)
        self.assertIn("bi bi-egg-fried", html)
        self.assertIn("max-width: 70ch", html)

    def test_render_menus_transmet_service_et_mode_compact(self):
        html = self._render(
            "pretgo_menus", {"service": "soir", "mode_compact": False}
        )
        self.assertIn('"service": "soir"', html)
        self.assertIn('"mode_compact": false', html)
        self.assertIn("DISH_EMOJIS", html)
        self.assertIn("--pm-fit", html)

    def test_reglages_menus_service_et_mode_compact_dans_l_editeur(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "static" / "js" / "slides.js"
        ).read_text(encoding="utf-8")
        bloc = source.split("pretgo_menus: {", 1)[1].split("meteo: {", 1)[0]
        self.assertIn("key: 'service'", bloc)
        self.assertIn("value: 'midi', label: 'Midi seul'", bloc)
        self.assertIn("default: 'midi'", bloc)
        self.assertIn("key: 'mode_compact'", bloc)
        self.assertIn("default: true", bloc)

    def test_url_docker_remplace_localhost_par_le_gateway(self):
        with mock.patch.object(self.api_pretgo.os.path, "exists", return_value=True):
            self.assertEqual(
                self.api_pretgo._default_pretgo_url(),
                "http://host.docker.internal:5000",
            )
            self.assertEqual(
                self.api_pretgo._docker_reachable_url("http://localhost:5000"),
                "http://host.docker.internal:5000",
            )
            self.assertEqual(
                self.api_pretgo._docker_reachable_url("http://127.0.0.1:5000"),
                "http://host.docker.internal:5000",
            )
            self.assertEqual(
                self.api_pretgo._docker_reachable_url("http://pretgo:5000"),
                "http://pretgo:5000",
            )

    def test_url_locale_hors_docker_reste_localhost(self):
        with mock.patch.object(self.api_pretgo.os.path, "exists", return_value=False):
            self.assertEqual(
                self.api_pretgo._default_pretgo_url(),
                "http://localhost:5000",
            )
            self.assertEqual(
                self.api_pretgo._docker_reachable_url("http://localhost:5000"),
                "http://localhost:5000",
            )

    def test_render_echappe_la_configuration(self):
        charge = "</script><script>alert(1)</script>"
        html = self._render("pretgo_tournee", {"tri": charge})
        self.assertNotIn("</script><script>alert(1)", html)
        self.assertIn("\\u003c/script\\u003e", html)

    # ── API tournée ───────────────────────────────────────────
    def test_api_tournee_transmet_date_et_tri(self):
        fake = self._patch_client()
        body = self._get("/api/pretgo/tournee?tri=salle")

        self.assertTrue(body["success"])
        self.assertEqual(body["state"], "fresh")
        self.assertEqual(body["data"]["count"], 2)
        self.assertEqual(fake.calls[0][0], "tournee")
        self.assertEqual(fake.calls[0][1]["tri"], "salle")
        self.assertEqual(fake.calls[0][1]["date"], JOUR_FIGE.isoformat())
        self.assertIsNone(fake.calls[0][1]["time"])

    def test_api_tournee_enrichit_le_nom_courant_et_garde_le_repli(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_FRESH

        payload = json.loads(json.dumps(TOURNEE))
        payload["stops"][0]["students"][0]["fiche_id"] = "h-0001"
        self._patch_client(tournee=PretGoResult(STATE_FRESH, payload))
        with mock.patch(
            "annuaire_noms.noms_courants",
            return_value={"h-0001": "Marie MARTIN"},
        ):
            body = self._get("/api/pretgo/tournee")
        eleve = body["data"]["stops"][0]["students"][0]
        self.assertEqual(eleve["nom_courant"], "Marie MARTIN")
        self.assertEqual(eleve["name"], "DUPONT Marie")

        with mock.patch("annuaire_noms.noms_courants", return_value={}):
            body = self._get("/api/pretgo/tournee")
        eleve = body["data"]["stops"][0]["students"][0]
        self.assertEqual(eleve["nom_courant"], "")
        self.assertEqual(eleve["name"], "DUPONT Marie")

    def test_api_tournee_transmet_l_heure(self):
        fake = self._patch_client()
        self._get("/api/pretgo/tournee?time=10:30")
        self.assertEqual(fake.calls[0][1]["time"], "10:30")

    def test_api_tournee_normalise_l_heure(self):
        fake = self._patch_client()
        self._get("/api/pretgo/tournee?time=9:05")
        self.assertEqual(fake.calls[0][1]["time"], "09:05")

    def test_api_tournee_date_invalide_est_une_400(self):
        body = self._get("/api/pretgo/tournee?date=07-12-2026", expected=400)
        self.assertFalse(body["success"])
        self.assertEqual(body["code"], "invalid_date")

    def test_api_tournee_heure_invalide_est_une_400(self):
        body = self._get("/api/pretgo/tournee?time=25:90", expected=400)
        self.assertFalse(body["success"])
        self.assertEqual(body["code"], "invalid_time")

    def test_la_reponse_ne_contient_pas_le_jeton(self):
        self._patch_client()
        raw = self.client.get("/api/pretgo/tournee").get_data(as_text=True)
        self.assertNotIn("jeton-test", raw)
        self.assertNotIn("PRETGO_API_TOKEN", raw)

    # ── API menus ─────────────────────────────────────────────
    def _menus_payload(self, start=None):
        start = start or _monday()
        end = start + timedelta(days=6)
        return {
            "week_start": start.isoformat(),
            "week_end": end.isoformat(),
            "source": "PageMenus",
            "days": [
                {
                    "date": start.isoformat(),
                    "weekday": "lundi",
                    "meals": [
                        {
                            "kind": "midi",
                            "label": "DÉJEUNER",
                            "dishes": [
                                {
                                    "category": "Entrée",
                                    "items": [
                                        {
                                            "name": "Salade",
                                            "allergens": ["Arachides"],
                                            "quality_labels": ["Produits locaux"],
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
        }

    def test_api_menus_filtre_la_semaine_suivante(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_FRESH

        start = _monday()
        next_start = start + timedelta(days=7)
        payload = self._menus_payload(start)
        payload["days"].append(
            {
                "date": next_start.isoformat(),
                "weekday": "lundi",
                "meals": [{"kind": "midi", "label": "DÉJEUNER", "dishes": []}],
            }
        )
        self._patch_client(menus=PretGoResult(STATE_FRESH, payload))

        body = self._get("/api/pretgo/menus")

        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["today"], JOUR_FIGE.isoformat())
        self.assertEqual(body["data"]["week_start"], start.isoformat())
        self.assertEqual(
            [day["date"] for day in body["data"]["days"]], [start.isoformat()]
        )
        self.assertNotIn(next_start.isoformat(), json.dumps(body))

    def test_api_menus_refuse_une_autre_semaine(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_FRESH

        next_start = _monday() + timedelta(days=7)
        payload = self._menus_payload(next_start)
        self._patch_client(menus=PretGoResult(STATE_FRESH, payload))

        body = self._get("/api/pretgo/menus")

        self.assertFalse(body["success"])
        self.assertEqual(body["state"], "unavailable")
        self.assertEqual(body["code"], "week_mismatch")
        self.assertIsNone(body["data"])
        self.assertNotIn(next_start.isoformat(), json.dumps(body))

    def test_api_menus_repli_cache_reste_servi(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_CACHE

        payload = self._menus_payload()
        payload["days"][0]["meals"][0]["dishes"][0]["items"][0]["name"] = "Salade en cache"
        self._patch_client(
            menus=PretGoResult(
                STATE_CACHE,
                payload,
                code="pronote_unavailable",
                error="Pronote indisponible",
                fetched_at="2026-12-06T09:00:00+00:00",
                age_seconds=180,
                from_cache=True,
                warning="Pronote indisponible. Dernière donnée connue conservée (180 s).",
            )
        )

        body = self._get("/api/pretgo/menus")

        self.assertTrue(body["success"])
        self.assertEqual(body["state"], "cache")
        self.assertEqual(body["age_seconds"], 180)
        self.assertTrue(body["from_cache"])
        self.assertEqual(body["data"]["days"][0]["meals"][0]["dishes"][0]["items"][0]["name"], "Salade en cache")

    def test_api_menus_pretgo_indisponible_reste_200(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_UNAVAILABLE

        self._patch_client(
            menus=PretGoResult(
                STATE_UNAVAILABLE,
                None,
                code="pronote_unavailable",
                error="Pronote indisponible",
                status=503,
            )
        )

        body = self._get("/api/pretgo/menus")

        self.assertFalse(body["success"])
        self.assertEqual(body["state"], "unavailable")
        self.assertEqual(body["code"], "pronote_unavailable")
        self.assertIsNone(body["data"])

    def test_api_menus_jeton_invalide_ne_plante_pas(self):
        from fabsuite_core.pretgo_client import PretGoResult, STATE_UNAVAILABLE

        self._patch_client(
            menus=PretGoResult(
                STATE_UNAVAILABLE,
                None,
                code="unauthorized",
                error="Jeton PretGo absent ou refusé.",
                status=401,
            )
        )

        body = self._get("/api/pretgo/menus")

        self.assertFalse(body["success"])
        self.assertEqual(body["code"], "unauthorized")
        self.assertEqual(body["status"], 401)
        self.assertEqual(self.client.get("/api/pretgo/menus").status_code, 200)

    def test_api_menus_ne_contacte_pas_pretgo_pour_le_rendu(self):
        fake = self._patch_client()
        self._render("pretgo_menus", {})
        self._render("pretgo_tournee", {})
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
