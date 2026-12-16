"""Tests de la page Tournee du jour et de son cache.

La page est protegee par la connexion admin, rend les quatre rubriques depuis
un resultat injecte, degrade proprement si Pronote est indisponible et ne
modifie pas la base PretGo.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"
os.environ["FABSUITE_PRONOTE_ENABLED"] = "1"

import database  # noqa: E402
import tournee_service  # noqa: E402


class TourneePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-tournee-page-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config.update(TESTING=True, SECRET_KEY="test-tournee-page")
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        from tournee_service import clear_cache

        clear_cache()
        self.client = self.app.test_client()
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
        self._layout_dir = tempfile.mkdtemp(prefix="pretgo-layout-")
        self._layout_path = os.path.join(self._layout_dir, "etablissement.json")
        self.addCleanup(shutil.rmtree, self._layout_dir, True)
        # La base de test est commune a la classe : repartir d'une disposition
        # vide a chaque test, sinon la configuration d'un test fuit au suivant.
        from tournee_lib import LAYOUT_DB_KEY

        conn = database.get_db()
        try:
            conn.execute(
                "DELETE FROM parametres WHERE cle IN (?, ?, ?, ?)",
                (
                    LAYOUT_DB_KEY,
                    "tournee_lieu_repli",
                    "tournee_derniere_donnee",
                    "tournee_derniere_erreur",
                ),
            )
            conn.commit()
        finally:
            conn.close()
        patcher = mock.patch.dict(
            os.environ,
            {"PRETGO_ETABLISSEMENT_CONFIG": self._layout_path},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def _fixture():
        return {
            "date": "2026-12-07",
            "at": "10:30",
            "count": 4,
            "total": 4,
            "truncated": False,
            "tournee_count": 1,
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
            "pause": [
                {
                    "name": "MARTIN Paul",
                    "class": "502",
                    "materiel": ["Clé USB"],
                    "status": "pause",
                    "start": "12:05",
                    "end": "13:00",
                }
            ],
            "eps": [
                {
                    "name": "BERNARD Luc",
                    "class": "503",
                    "materiel": ["Casque"],
                    "status": "eps",
                    "start": "10:15",
                    "end": "11:10",
                }
            ],
            "personnel": [
                {
                    "name": "DURAND Sophie",
                    "class": "",
                    "materiel": ["Badge"],
                    "status": "personnel",
                    "personnel_label": "Personnel de direction",
                }
            ],
            "no_course": [],
            "unresolved": [],
            "pronote_requests": 7,
        }

    def _url(self, at="10:30"):
        return f"/tournee?date=2026-12-07&time={at}"

    def test_page_requires_login(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_default_url_redirects_to_current_date_and_time(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get("/tournee", follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Tournée du jour", response.get_data(as_text=True))

    def test_page_defaults_to_the_tour_departure_time(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ) as get:
            response = self.admin.get("/tournee?date=2026-12-07")

        self.assertEqual(response.status_code, 200)
        _args, kwargs = get.call_args
        self.assertIsNone(kwargs["day_start"])
        self.assertIsNone(kwargs["day_end"])
        self.assertEqual(kwargs["tournee_minutes"], 45)
        body = response.get_data(as_text=True)
        self.assertIn("Tournée de 45 min", body)
        self.assertIn("Heure de départ", body)
        self.assertNotIn("Journée complète", body)

    def test_page_accepts_an_explicit_range_for_existing_callers(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ) as get:
            response = self.admin.get(
                "/tournee?date=2026-12-07&debut=09:00&fin=12:00"
            )

        self.assertEqual(response.status_code, 200)
        _args, kwargs = get.call_args
        self.assertEqual(kwargs["day_start"], dt.time(9, 0))
        self.assertEqual(kwargs["day_end"], dt.time(12, 0))
        body = response.get_data(as_text=True)
        self.assertIn("09:00–12:00", body)
        self.assertIn("Plage horaire", body)
        self.assertNotIn("Journée complète", body)

    def test_fallback_place_is_saved_in_the_database(self):
        response = self.admin.post(
            "/tournee/etablissement",
            data={
                "date": "2026-12-07",
                "debut": "08:00",
                "fin": "18:00",
                "action": "fallback",
                "lieu_repli": "  Vie   scolaire  ",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            database.get_setting("tournee_lieu_repli", ""), "Vie scolaire"
        )

    def test_page_renders_the_four_sections_from_injected_data(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url())

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        for expected in (
            "Tournée",
            "Hors tournée — pause",
            "Hors tournée — EPS",
            "Personnel",
            "L120",
            "DUPONT Marie",
            "MARTIN Paul",
            "BERNARD Luc",
            "DURAND Sophie",
            "Personnel de direction",
            "Calculatrice",
            "requête",
            "Pronote",
        ):
            self.assertIn(expected, body)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_page_shows_the_pause_banner_with_a_resume_button(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["pause_notice"] = {
            "active": True,
            "count": 4,
            "total": 4,
            "resume_at": "13:00",
            "message": (
                "La tournée de 12:30 tombe pendant la pause méridienne "
                "(4 élèves sur 4). Reprendre à 13:00."
            ),
        }
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._url("12:30"))

        body = response.get_data(as_text=True)
        self.assertIn("tombe pendant la pause méridienne", body)
        self.assertIn("Reprendre à 13:00", body)
        self.assertIn('name="reprendre" value="13:00"', body)
        self.assertIn("tournee-refresh-form", body)

    def test_page_makes_a_partial_selection_visible(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload.update({"count": 1, "total": 4, "truncated": True})
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._url())

        body = response.get_data(as_text=True)
        self.assertIn("Sélection partielle : 1 élève", body)
        self.assertIn("sur 4 retards, les plus anciens d'abord.", body)

    def test_page_degrades_cleanly_when_pronote_is_unavailable(self):
        from routes import tournee as tournee_route
        from tournee_service import TourneeUnavailable

        with mock.patch.object(
            tournee_route,
            "get_tournee",
            side_effect=TourneeUnavailable(
                "Pronote injoignable, tournée indisponible."
            ),
        ):
            response = self.admin.get(self._url())

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Pronote injoignable, tournée indisponible.", body)
        self.assertNotIn("DUPONT Marie", body)

    def test_cache_avoids_a_second_gateway_call_for_same_date_and_time(self):
        import tournee_service

        calls = []

        def gateway_factory(day):
            calls.append(day)
            return object()

        with mock.patch.object(
            tournee_service, "run_tournee", return_value=self._fixture()
        ) as run:
            first = tournee_service.get_tournee(
                Path(self._tmpdir) / "cache.db",
                dt.date(2026, 12, 7),
                dt.time(10, 30),
                gateway_factory=gateway_factory,
            )
            second = tournee_service.get_tournee(
                Path(self._tmpdir) / "cache.db",
                dt.date(2026, 12, 7),
                dt.time(10, 30),
                gateway_factory=gateway_factory,
            )
            tournee_service.get_tournee(
                Path(self._tmpdir) / "cache.db",
                dt.date(2026, 12, 7),
                dt.time(10, 31),
                gateway_factory=gateway_factory,
            )

        self.assertEqual(first, second)
        self.assertEqual(len(calls), 2)
        self.assertEqual(run.call_count, 2)

    def test_service_defaults_to_the_instant(self):
        import tournee_service

        with mock.patch.object(
            tournee_service, "run_tournee", return_value=self._fixture()
        ) as run:
            tournee_service.get_tournee(
                Path(self._tmpdir) / "service-default.db",
                dt.date(2026, 12, 7),
                dt.time(10, 30),
                gateway_factory=lambda day: object(),
            )

        _args, kwargs = run.call_args
        self.assertIsNone(kwargs["day_start"])
        self.assertIsNone(kwargs["day_end"])
        self.assertEqual(kwargs["tournee_minutes"], 45)

    def _print_url(self):
        return self._url().replace("/tournee?", "/tournee/imprimer?")

    def test_print_link_is_visible_on_tournee_page(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url())

        body = response.get_data(as_text=True)
        self.assertIn("/tournee/imprimer", body)
        self.assertIn("time=10:30", body)
        self.assertIn("Planning du jour (imprimable)", body)

    def test_print_page_requires_login(self):
        response = self.client.get(self._print_url())
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_print_page_uses_the_same_tournee_and_draws_checkboxes(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ) as get:
            page = self.admin.get(self._url())
            printable = self.admin.get(self._print_url())

        self.assertEqual(page.status_code, 200)
        self.assertEqual(printable.status_code, 200)
        self.assertEqual(get.call_count, 2)
        first_args, first_kwargs = get.call_args_list[0]
        second_args, second_kwargs = get.call_args_list[1]
        self.assertEqual(first_args, second_args)
        # La page est un parcours a un instant ; la feuille reste le planning
        # de la journee complete, comme avant P30.
        self.assertIsNone(first_kwargs["day_start"])
        self.assertEqual(first_kwargs["tournee_minutes"], 45)
        self.assertEqual(second_kwargs["day_start"], dt.time(8, 0))
        self.assertEqual(second_kwargs["day_end"], dt.time(18, 0))

        page_body = page.get_data(as_text=True)
        print_body = printable.get_data(as_text=True)
        for expected in (
            "DUPONT Marie",
            "506",
            "Calculatrice",
            "L120",
            "10:15–11:10",
        ):
            self.assertIn(expected, page_body)
            self.assertIn(expected, print_body)
        self.assertEqual(print_body.count('class="checkbox"'), 1)
        self.assertIn("Planning de la journée", print_body)
        self.assertIn("Heure de génération", print_body)
        self.assertIn("Ordre de visite", print_body)
        self.assertIn("Créneau, puis salle", print_body)

    def test_page_shows_people_without_a_room_and_their_reason(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["personnel"] = []
        payload["sans_salle"] = [
            {
                "name": "DORN <script>alert(1)</script>",
                "class": "",
                "personnel_label": "Professeur",
                "materiel": ["Calculatrice"],
                "status": "personnel",
                "sans_salle": True,
                "sans_salle_raison": "aucun cours ni salle des professeurs connu",
                "duplicate_note": "Doublon d'identifiant : #DORN fusionné.",
            }
        ]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._url())

        body = response.get_data(as_text=True)
        self.assertIn("Sans salle — à localiser", body)
        self.assertIn("Salle inconnue", body)
        self.assertIn("aucun cours ni salle des professeurs connu", body)
        self.assertIn("Doublon d", body)
        self.assertIn("&lt;script&gt;alert", body)
        self.assertNotIn("<script>alert", body)

    def test_print_sheet_keeps_people_without_a_room(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["sans_salle"] = [
            {
                "name": "DORN Daniel",
                "class": "",
                "personnel_label": "Professeur",
                "materiel": ["Calculatrice"],
                "status": "personnel",
                "sans_salle": True,
                "sans_salle_raison": "aucun cours ni salle des professeurs connu",
                "duplicate_note": "Doublon d'identifiant : #DORN fusionné.",
            }
        ]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._print_url())

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Sans salle — à localiser", body)
        self.assertIn("DORN Daniel", body)
        self.assertIn("aucun cours ni salle des professeurs connu", body)
        self.assertIn("Salle non précisée", body)

    def test_print_page_labels_a_teacher_instead_of_classe_inconnue(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["stops"][0]["students"] = [
            {
                "name": "LEROY Eric",
                "class": "",
                "personnel_label": "Professeur",
                "materiel": ["Badge"],
                "status": "en_cours",
            }
        ]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._print_url())

        body = response.get_data(as_text=True)
        self.assertIn("Professeur", body)
        self.assertNotIn("Classe inconnue", body)

    def test_print_page_shows_partial_selection(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload.update({"count": 1, "total": 4, "truncated": True})
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._print_url())

        body = response.get_data(as_text=True)
        self.assertIn("Sélection partielle : 1 élève", body)
        self.assertIn("sur 4 retards, les plus anciens d'abord.", body)

    def test_print_page_has_no_navigation_or_buttons(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._print_url())

        body = response.get_data(as_text=True)
        self.assertNotIn("<nav", body.lower())
        self.assertNotIn("<button", body.lower())
        self.assertNotIn('class="btn', body)
        self.assertNotIn("onclick=", body.lower())

    def test_print_page_handles_empty_stops(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["stops"] = []
        payload["tournee_count"] = 0
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._print_url())

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Aucun élève à retrouver en cours sur cette journée.", body
        )
        self.assertNotIn('class="checkbox"', body)

    def test_print_page_degrades_cleanly_when_pronote_is_unavailable(self):
        from routes import tournee as tournee_route
        from tournee_service import TourneeUnavailable

        with mock.patch.object(
            tournee_route,
            "get_tournee",
            side_effect=TourneeUnavailable(
                "Pronote injoignable, tournée indisponible."
            ),
        ):
            response = self.admin.get(self._print_url())

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Tournée indisponible.", body)
        self.assertIn("Pronote injoignable, tournée indisponible.", body)
        self.assertNotIn("DUPONT Marie", body)

    def test_print_page_does_not_write_to_the_database(self):
        from routes import tournee as tournee_route

        before = self._db_layout_raw()
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._print_url())
        after = self._db_layout_raw()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(before, after)

    def _seed_layout(self):
        """Écrit la configuration dans le fichier de repli, pas dans la base."""
        import tournee_lib

        layout = tournee_lib.parse_layout(
            {
                "version": 1,
                "etablissement": "Lycée Test",
                "zones": [{"id": "A1", "nom": "Bâtiment A", "ordre": 10}],
                "salles": [{"motif": "L1*", "zone": "A1"}],
                "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
            }
        )
        tournee_lib.write_layout(layout, self._layout_path)

    def _seed_file_layout(self):
        import tournee_lib

        layout = tournee_lib.parse_layout(
            {
                "version": 1,
                "etablissement": "Fichier de repli",
                "zones": [
                    {"id": "F1", "nom": "Bâtiment fichier", "ordre": 5}
                ],
                "salles": [{"motif": "L1*", "zone": "F1"}],
                "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
            }
        )
        tournee_lib.write_layout(layout, self._layout_path)

    def _seed_db_layout(self):
        import tournee_lib

        layout = tournee_lib.parse_layout(
            {
                "version": 1,
                "etablissement": "Base PretGo",
                "zones": [
                    {"id": "B1", "nom": "Bâtiment base", "ordre": 10}
                ],
                "salles": [{"motif": "L1*", "zone": "B1"}],
                "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
            }
        )
        tournee_lib.save_layout(layout, database.DATABASE_PATH)

    def _db_layout_raw(self):
        from tournee_lib import LAYOUT_DB_KEY

        conn = sqlite3.connect(database.DATABASE_PATH)
        try:
            row = conn.execute(
                "SELECT valeur FROM parametres WHERE cle = ?",
                (LAYOUT_DB_KEY,),
            ).fetchone()
        finally:
            conn.close()
        return row[0] if row is not None else None

    def _saved_layout(self):
        raw = self._db_layout_raw()
        return json.loads(raw) if raw else None

    def _post_layout(self, action, **fields):
        payload = {"date": "2026-12-07", "time": "10:30", "action": action}
        payload.update(fields)
        return self.admin.post(
            "/tournee/etablissement", data=payload, follow_redirects=True
        )

    def test_page_offers_the_four_sort_choices(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url())

        body = response.get_data(as_text=True)
        for value in ("heure_salle", "salle", "urgence", "etablissement"):
            self.assertIn(f'value="{value}"', body)
        self.assertIn("Créneau, puis salle", body)
        self.assertIn("Salle, puis créneau", body)
        self.assertIn("Retard le plus long d&#39;abord", body)
        self.assertIn("Adapter l'ordre à mon établissement", body)

    def test_page_sorts_by_zones_and_shows_the_preview(self):
        from routes import tournee as tournee_route

        self._seed_layout()
        payload = self._fixture()
        payload["stops"] = [
            {
                "start": "10:15",
                "end": "11:10",
                "room": "Z9",
                "students": [
                    {"name": "AAA Anna", "class": "501", "materiel": ["X"]}
                ],
            },
            {
                "start": "10:15",
                "end": "11:10",
                "room": "L120",
                "students": [
                    {"name": "DUPONT Marie", "class": "506", "materiel": ["X"]}
                ],
            },
            {
                "start": "10:15",
                "end": "11:10",
                "room": "B2",
                "students": [
                    {"name": "MARTIN Paul", "class": "502", "materiel": ["X"]}
                ],
            },
        ]
        payload["tournee_count"] = 3

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(self._url() + "&tri=etablissement")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        start = body.index("Aperçu de l'ordre obtenu")
        preview = body[start : body.index("</ol>", start)]
        self.assertLess(preview.index("L120"), preview.index("B2"))
        self.assertLess(preview.index("B2"), preview.index("Z9"))
        self.assertIn("Bâtiment A", body)

    def test_missing_layout_falls_back_to_default_without_error(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url() + "&tri=etablissement")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Aucune disposition enregistrée", body)
        self.assertIn("DUPONT Marie", body)

    def test_invalid_layout_warns_and_falls_back(self):
        from routes import tournee as tournee_route

        Path(self._layout_path).write_text("{", encoding="utf-8")
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url() + "&tri=etablissement")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Fichier de repli invalide", body)
        self.assertIn("Tri par défaut utilisé", body)
        self.assertIn("DUPONT Marie", body)

    def test_form_adds_a_zone_then_a_room(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout(
                "add_zone", zone_id="A1", zone_nom="Bâtiment A", zone_ordre="20"
            )
        self.assertIn("Zone « A1 » ajoutée.", response.get_data(as_text=True))
        saved = self._saved_layout()
        self.assertEqual(saved["zones"][0]["id"], "A1")
        self.assertEqual(saved["zones"][0]["ordre"], 20)
        self.assertFalse(Path(self._layout_path).exists())

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("add_room", motif="L1*", zone="A1")
        self.assertIn(
            "Salle « L1* » ajoutée dans « Bâtiment A ».",
            response.get_data(as_text=True),
        )
        saved = self._saved_layout()
        self.assertEqual(saved["salles"], [{"motif": "L1*", "zone": "A1"}])

    def test_form_refuses_a_room_in_an_unknown_zone(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("add_room", motif="L1*", zone="NOPE")

        self.assertIn("n&#39;existe pas", response.get_data(as_text=True))
        self.assertIsNone(self._db_layout_raw())

    def test_form_refuses_to_delete_a_zone_still_used(self):
        from routes import tournee as tournee_route

        self._seed_db_layout()
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("remove_zone", zone_id="B1")

        self.assertIn("Impossible de retirer", response.get_data(as_text=True))
        self.assertEqual(self._saved_layout()["zones"][0]["id"], "B1")

    def test_form_deletes_a_room_then_its_zone(self):
        from routes import tournee as tournee_route

        self._seed_db_layout()
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            self._post_layout("remove_room", index="0")
        self.assertEqual(self._saved_layout()["salles"], [])

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            self._post_layout("remove_zone", zone_id="B1")
        self.assertEqual(self._saved_layout()["zones"], [])

    def test_form_saves_to_database_even_when_fallback_file_is_invalid(self):
        from routes import tournee as tournee_route

        Path(self._layout_path).write_text("{", encoding="utf-8")
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout(
                "add_zone", zone_id="A1", zone_ordre="10"
            )

        body = response.get_data(as_text=True)
        self.assertIn("Zone « A1 » ajoutée.", body)
        self.assertEqual(self._saved_layout()["zones"][0]["id"], "A1")
        self.assertEqual(
            Path(self._layout_path).read_text(encoding="utf-8"), "{"
        )

    def test_database_configuration_takes_priority_over_the_file(self):
        from routes import tournee as tournee_route

        self._seed_file_layout()
        self._seed_db_layout()
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.get(self._url() + "&tri=etablissement")

        body = response.get_data(as_text=True)
        self.assertIn("Bâtiment base", body)
        self.assertNotIn("Bâtiment fichier", body)
        self.assertIn("base PretGo", body)

    def test_import_valid_layout_saves_it_to_database(self):
        from routes import tournee as tournee_route

        payload = json.dumps(
            {
                "version": 1,
                "etablissement": "Lycée importé",
                "zones": [
                    {"id": "C1", "nom": "Bâtiment C", "ordre": 30}
                ],
                "salles": [{"motif": "C1*", "zone": "C1"}],
                "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "import",
                    "fichier": (io.BytesIO(payload), "etablissement.json"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )

        body = response.get_data(as_text=True)
        self.assertIn("Configuration importée", body)
        saved = self._saved_layout()
        self.assertEqual(saved["etablissement"], "Lycée importé")
        self.assertEqual(saved["zones"][0]["id"], "C1")
        self.assertEqual(
            saved["salles"], [{"motif": "C1*", "zone": "C1"}]
        )
        self.assertFalse(Path(self._layout_path).exists())

    def test_import_invalid_layout_is_refused_with_a_message(self):
        from routes import tournee as tournee_route

        payload = json.dumps(
            {
                "version": 1,
                "zones": [{"id": "A1"}],
                "salles": [{"motif": "L1*", "zone": "NOPE"}],
            }
        ).encode("utf-8")
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "import",
                    "fichier": (io.BytesIO(payload), "etablissement.json"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )

        body = response.get_data(as_text=True)
        self.assertIn("n&#39;existe pas", body)
        self.assertIsNone(self._db_layout_raw())

    def test_import_invalid_json_is_refused_with_a_message(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "import",
                    "fichier": (io.BytesIO(b"{"), "etablissement.json"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )

        self.assertIn(
            "Fichier de configuration illisible",
            response.get_data(as_text=True),
        )
        self.assertIsNone(self._db_layout_raw())

    def test_export_returns_the_standard_json(self):
        self._seed_db_layout()

        response = self.admin.get("/tournee/etablissement/export")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'attachment; filename="etablissement.json"',
            response.headers["Content-Disposition"],
        )
        self.assertTrue(
            response.headers["Content-Type"].startswith("application/json")
        )
        payload = json.loads(response.get_data(as_text=True))
        self.assertEqual(
            set(payload),
            {"version", "etablissement", "zones", "salles", "defaut"},
        )
        self.assertEqual(payload["version"], 3)
        self.assertEqual(payload["zones"][0]["id"], "B1")
        self.assertEqual(payload["salles"], [{"motif": "L1*", "zone": "B1"}])

    def test_export_requires_login(self):
        response = self.client.get("/tournee/etablissement/export")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_tournee_reading_leaves_the_pretgo_database_untouched(self):
        import tournee_service
        import tournee_lib

        day = dt.date(2026, 12, 7)
        at = dt.time(10, 30)
        conn = database.get_db()
        try:
            person_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, classe, categorie, actif) "
                "VALUES ('DUPONT', 'Marie', '506', 'eleve', 1)"
            ).lastrowid
            conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, retour_confirme) "
                "VALUES (?, 'Calculatrice', ?, 1, 0)",
                (
                    person_id,
                    (dt.datetime.now() - dt.timedelta(days=30)).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        lesson = SimpleNamespace(
            start=dt.datetime(2026, 12, 7, 10, 15),
            end=dt.datetime(2026, 12, 7, 11, 10),
            subject="MATHEMATIQUES",
            teacher="",
            room="L120",
            group="",
            canceled=False,
        )
        gateway = tournee_lib.PronoteGateway(
            classes=[SimpleNamespace(id="506", name="506")],
            class_kinds={},
            roster=lambda class_obj, kind: [
                SimpleNamespace(name="DUPONT Marie", student_id="1", class_name="506")
            ],
            timetable=lambda hit, target_day: SimpleNamespace(
                status="ok", lessons=[lesson], attempts=[]
            ),
            summarize=lambda lessons, instant: ([lesson], None, []),
            personnel=lambda: ([], 0),
        )

        path = Path(database.DATABASE_PATH)
        before = path.read_bytes()
        before_mtime = path.stat().st_mtime_ns

        data = tournee_service.get_tournee(
            path, day, at, gateway_factory=lambda _day: gateway
        )

        self.assertEqual(data["count"], 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mtime_ns, before_mtime)


    def test_config_page_shows_detected_rooms_and_plain_vocabulary(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["rooms_seen"] = [
            "L115",
            "V302",
            "G1",
            "G2",
            "Forum",
            "Multimédia",
            "PSDS",
        ]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(
                "/tournee/etablissement?date=2026-12-07&time=10:30"
            )

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        for expected in (
            "Ordre de passage",
            "1. Zones de l’établissement",
            "2. Salles",
            "Salles",
            "L115",
            "V302",
            "G1",
            "G2",
            "Forum",
            "Multimédia",
            "PSDS",
            "vue aujourd’hui",
            "Numéro simple",
            "Étage puis numéro",
            "Ordre manuel",
            "3. Aperçu de l’ordre",
        ):
            self.assertIn(expected, body)
        self.assertNotIn("schéma", body.casefold())
        self.assertNotIn(">Motif<", body)

    def test_auto_zones_builds_lobau_vallin_geometres_and_special_rooms(self):
        from routes import tournee as tournee_route

        rooms = [
            "L115",
            "L132",
            "V302",
            "V132",
            "G1",
            "G2",
            "Forum",
            "Multimédia",
            "PSDS",
        ]
        payload = self._fixture()
        payload["rooms_seen"] = rooms
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "auto_zones",
                    "salles_disponibles": json.dumps(rooms),
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Zones proposées créées", response.get_data(as_text=True))
        saved = self._saved_layout()
        self.assertEqual(saved["version"], 3)
        self.assertEqual(
            {zone["id"]: zone["nom"] for zone in saved["zones"]},
            {"L": "LOBEAU", "V": "VALLIN", "G": "GÉOMÈTRES"},
        )
        modes = {zone["id"]: zone["mode"] for zone in saved["zones"]}
        self.assertEqual(modes, {"G": "simple", "L": "etage", "V": "etage"})
        for name in ("Forum", "Multimédia", "PSDS"):
            self.assertIn({"motif": name, "zone": "ZZ"}, saved["salles"])

    def test_save_config_keeps_dragged_zone_order_modes_and_manual_room(self):
        from routes import tournee as tournee_route

        payload = self._fixture()
        payload["rooms_seen"] = ["L115", "V302", "V132", "Forum"]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "save_config",
                    "etablissement": "Lycée Henri Loritz",
                    "defaut_nom": "Cas particuliers / ADMIN",
                    "salles_vues": json.dumps(payload["rooms_seen"]),
                    "zone_id": ["V", "L"],
                    "zone_nom": ["VALLIN", "LOBEAU"],
                    "zone_mode": ["etage", "etage"],
                    "salle_nom": ["V302", "V132", "L115", "Forum"],
                    "salle_zone": ["V", "V", "L", "ZZ"],
                    "salle_ordre": ["", "", "", "1"],
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Ordre de passage enregistré", response.get_data(as_text=True))
        saved = self._saved_layout()
        self.assertEqual(
            [(zone["id"], zone["mode"], zone["ordre"]) for zone in saved["zones"]],
            [("V", "etage", 10), ("L", "etage", 20)],
        )
        self.assertIn(
            {"motif": "Forum", "zone": "ZZ", "ordre": 1}, saved["salles"]
        )

    def test_save_config_names_the_room_and_action_when_its_zone_disappeared(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self.admin.post(
                "/tournee/etablissement",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "action": "save_config",
                    "zone_id": ["L"],
                    "zone_nom": ["LOBEAU"],
                    "zone_mode": ["etage"],
                    "salle_nom": ["L115"],
                    "salle_zone": ["NOPE"],
                    "salle_ordre": [""],
                },
                follow_redirects=True,
            )

        body = response.get_data(as_text=True)
        self.assertIn("La salle « L115 »", body)
        self.assertIn("zone qui n&#39;existe plus", body)
        self.assertIn("Choisissez « Cas particuliers / ADMIN »", body)
        self.assertIsNone(self._db_layout_raw())

    def test_delete_zone_reassigns_its_rooms_to_special_rooms(self):
        from routes import tournee as tournee_route

        self._seed_db_layout()
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("delete_zone", zone_id="B1")

        self.assertIn("retirée", response.get_data(as_text=True))
        self.assertIn("passent dans", response.get_data(as_text=True))
        saved = self._saved_layout()
        self.assertEqual(saved["zones"], [])
        self.assertEqual(saved["salles"], [{"motif": "L1*", "zone": "ZZ"}])

    def test_remove_button_is_offered_for_rooms_absent_from_pronote(self):
        from routes import tournee as tournee_route
        import tournee_lib

        layout = tournee_lib.parse_layout(
            {
                "version": 2,
                "zones": [{"id": "L", "nom": "LOBEAU", "ordre": 10}],
                "salles": [
                    {"motif": "L115", "zone": "L"},
                    {"motif": "L999", "zone": "L"},
                ],
                "defaut": {"zone": "ZZ", "nom": "Cas particuliers / ADMIN"},
            }
        )
        tournee_lib.save_layout(layout, database.DATABASE_PATH)
        payload = self._fixture()
        payload["rooms_seen"] = ["L115"]
        with mock.patch.object(
            tournee_route, "get_tournee", return_value=payload
        ):
            response = self.admin.get(
                "/tournee/etablissement?date=2026-12-07&time=10:30"
            )

        body = response.get_data(as_text=True)
        self.assertIn('name="retirer_salle" value="L999"', body)
        self.assertNotIn('name="retirer_salle" value="L115"', body)

        unknown = tournee_lib.catalog_rows(
            {"l999": {"nom": "L999", "premiere_vue": "", "derniere_vue": ""}}
        )
        self.assertEqual(unknown[0]["derniere_vue"], "")
        self.assertFalse(unknown[0]["ancienne"])

    def test_manual_room_can_be_removed_from_the_order_and_the_catalog(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            self._post_layout("add_room", motif="L999", zone="ZZ")
        self.assertEqual(
            self._saved_layout()["salles"], [{"motif": "L999", "zone": "ZZ"}]
        )

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("save_config", retirer_salle="L999")

        body = response.get_data(as_text=True)
        self.assertIn("Salle « L999 » retirée", body)
        self.assertEqual(self._saved_layout()["salles"], [])

    def test_removing_an_unknown_room_explains_what_to_do(self):
        from routes import tournee as tournee_route

        with mock.patch.object(
            tournee_route, "get_tournee", return_value=self._fixture()
        ):
            response = self._post_layout("save_config", retirer_salle="L999")

        body = response.get_data(as_text=True)
        self.assertIn("n&#39;est plus dans l&#39;ordre", body)
        self.assertIn("Rechargez la page", body)

    def test_room_prefix_is_read_without_a_complex_regular_expression(self):
        import tournee_lib

        self.assertEqual(tournee_lib.room_prefix("L115"), "L")
        self.assertEqual(tournee_lib.room_prefix(" L 115 "), "L")
        self.assertEqual(tournee_lib.room_prefix("G-10"), "G")
        self.assertEqual(tournee_lib.room_prefix("V_302"), "V")
        self.assertEqual(tournee_lib.room_prefix("Forum"), "")
        self.assertEqual(tournee_lib.room_prefix("L"), "")
        self.assertEqual(tournee_lib.room_prefix("   "), "")
        self.assertEqual(tournee_lib.room_prefix("ABCD115"), "")
        self.assertEqual(tournee_lib.proposed_zone_mode("L115"), "etage")
        self.assertEqual(tournee_lib.proposed_zone_mode("G1"), "simple")

    def test_version_one_layout_is_migrated_and_room_modes_are_ordered(self):
        import tournee_lib

        layout = tournee_lib.parse_layout(
            {
                "version": 1,
                "zones": [
                    {"id": "G", "nom": "GÉOMÈTRES", "ordre": 10},
                    {"id": "L", "nom": "LOBEAU", "ordre": 20},
                ],
                "salles": [
                    {"motif": "G10", "zone": "G"},
                    {"motif": "G2", "zone": "G"},
                    {"motif": "G1", "zone": "G"},
                    {"motif": "L115", "zone": "L"},
                    {"motif": "L205", "zone": "L"},
                    {"motif": "L99", "zone": "L"},
                ],
                "defaut": {"zone": "ZZ", "nom": "Cas particuliers / ADMIN"},
            }
        )
        self.assertEqual(layout.zones["g"].mode, "simple")
        simple = sorted(
            ["G10", "G2", "G1"],
            key=lambda room: tournee_lib._room_order_key(room, layout),
        )
        self.assertEqual(simple, ["G1", "G2", "G10"])

        layout.zones["l"].mode = "etage"
        floors = sorted(
            ["L205", "L115", "L99"],
            key=lambda room: tournee_lib._room_order_key(room, layout),
        )
        self.assertEqual(floors, ["L115", "L205", "L99"])

        layout.zones["l"].mode = "manuel"
        layout.rules[3].ordre = 2
        layout.rules[4].ordre = 1
        manual = sorted(
            ["L205", "L115", "L99"],
            key=lambda room: tournee_lib._room_order_key(room, layout),
        )
        self.assertEqual(manual, ["L205", "L115", "L99"])

        # Repasser en numéro simple ignore les ordres manuels sans les effacer.
        layout.zones["l"].mode = "simple"
        simple_again = sorted(
            ["L205", "L115", "L99"],
            key=lambda room: tournee_lib._room_order_key(room, layout),
        )
        self.assertEqual(simple_again, ["L99", "L115", "L205"])
        self.assertEqual(layout.rules[3].ordre, 2)
        self.assertEqual(tournee_lib.layout_to_dict(layout)["version"], 3)


    # ── Bouton unique : lecture du cache, puis interrogation Pronote ──────

    def _save_fixture(self):
        from tournee_snapshot import save_snapshot

        save_snapshot(
            self._fixture(),
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            tournee_minutes=45,
        )

    def test_page_load_only_reads_the_saved_snapshot(self):
        """Aucun appel Pronote au chargement, même avec un cache mémoire vide."""
        self._save_fixture()
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Pronote ne doit pas partir au chargement."),
        ):
            response = self.admin.get(self._url())

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("DUPONT Marie", body)
        self.assertIn("Dernières données enregistrées", body)
        self.assertNotIn("Aucune tournée n'est encore enregistrée", body)

    def test_empty_page_explains_how_to_fetch_the_tournee(self):
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Pronote ne doit pas partir au chargement."),
        ):
            response = self.admin.get(self._url())

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Aucune tournée n'est encore enregistrée", body)
        self.assertIn("Interroger Pronote", body)
        self.assertIn('action="/tournee/rafraichir"', body)
        self.assertIn("Interrogation de Pronote…", body)

    def test_refresh_button_queries_pronote_then_displays_and_saves(self):
        from tournee_snapshot import read_snapshot

        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            return_value=self._fixture(),
        ) as compute:
            response = self.admin.post(
                "/tournee/rafraichir",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "duree": "45",
                    "tri": "heure_salle",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(compute.call_count, 1)
        body = response.get_data(as_text=True)
        self.assertIn("DUPONT Marie", body)
        self.assertIn("Dernières données enregistrées", body)
        snapshot = read_snapshot()
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["request"]["date"], "2026-12-07")
        self.assertEqual(snapshot["data"]["stops"][0]["room"], "L120")

    def test_pronote_failure_keeps_the_old_data_and_shows_a_message(self):
        from pronote_tournee import PronoteUnavailable
        from tournee_snapshot import read_snapshot

        self._save_fixture()
        before = read_snapshot()
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=PronoteUnavailable(
                "Identifiants refusés par Pronote. Vérifiez la connexion."
            ),
        ):
            response = self.admin.post(
                "/tournee/rafraichir",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "duree": "45",
                    "tri": "heure_salle",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Identifiants refusés par Pronote", body)
        self.assertIn("Réessayer", body)
        self.assertIn("DUPONT Marie", body)
        self.assertIn("Les données précédentes restent affichées", body)
        self.assertEqual(read_snapshot(), before)

    def test_saved_tournee_survives_a_restart_without_pronote(self):
        """Cache mémoire vidé et nouveau client : la base suffit."""
        self._save_fixture()
        tournee_service.clear_cache()
        restarted = self.app.test_client()
        with restarted.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False

        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Pronote ne doit pas être appelé."),
        ):
            response = restarted.get(self._url())

        self.assertEqual(response.status_code, 200)
        self.assertIn("DUPONT Marie", response.get_data(as_text=True))

    def test_other_date_shows_the_saved_context_without_a_stale_error(self):
        from tournee_snapshot import request_payload, save_error

        self._save_fixture()
        save_error(
            "Ancienne erreur du 7 décembre.",
            request=request_payload(
                day=dt.date(2026, 12, 7),
                at=dt.time(10, 30),
                tournee_minutes=45,
            ),
        )
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Pronote ne doit pas partir au chargement."),
        ):
            response = self.admin.get(
                "/tournee?date=2026-12-08&time=13:00&duree=45&tri=heure_salle"
            )

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertNotIn("Ancienne erreur du 7 décembre", body)
        self.assertIn("07/12/2026", body)
        self.assertIn("départ 10:30", body)
        self.assertNotIn("08/12/2026", body)

    def test_second_refresh_replaces_the_snapshot_without_duplicate(self):
        from tournee_snapshot import SNAPSHOT_KEY, read_snapshot

        first = self._fixture()
        second = self._fixture()
        second["stops"][0]["room"] = "B2"
        for payload in (first, second):
            with mock.patch.object(
                tournee_service,
                "_compute_with_timeout",
                return_value=payload,
            ):
                response = self.admin.post(
                    "/tournee/rafraichir",
                    data={
                        "date": "2026-12-07",
                        "time": "10:30",
                        "duree": "45",
                        "tri": "heure_salle",
                    },
                    follow_redirects=True,
                )
            self.assertEqual(response.status_code, 200)

        snapshot = read_snapshot()
        self.assertEqual(snapshot["data"]["stops"][0]["room"], "B2")
        conn = database.get_db()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM parametres WHERE cle = ?",
                (SNAPSHOT_KEY,),
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(count, 1)

    def test_pause_resume_button_triggers_a_real_refresh(self):
        from tournee_snapshot import read_snapshot

        fixture = self._fixture()
        fixture["pause_notice"] = {
            "active": True,
            "message": "Pause méridienne en cours.",
            "resume_at": "13:00",
        }
        from tournee_snapshot import save_snapshot

        save_snapshot(
            fixture,
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            tournee_minutes=45,
        )

        page = self.admin.get(self._url()).get_data(as_text=True)
        self.assertIn('name="reprendre" value="13:00"', page)

        with mock.patch.object(
            tournee_service, "_compute_with_timeout", return_value=fixture
        ) as compute:
            response = self.admin.post(
                "/tournee/rafraichir",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "duree": "45",
                    "tri": "heure_salle",
                    "reprendre": "13:00",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(compute.call_args[0][2], dt.time(13, 0))
        self.assertEqual(read_snapshot()["request"]["time"], "13:00")
        self.assertIn("départ 13:00", response.get_data(as_text=True))

    def test_back_to_now_button_triggers_a_real_refresh(self):
        from tournee_snapshot import read_snapshot

        self._save_fixture()
        with mock.patch.object(
            tournee_service, "_compute_with_timeout", return_value=self._fixture()
        ):
            response = self.admin.post(
                "/tournee/rafraichir",
                data={
                    "date": "2026-12-07",
                    "time": "10:30",
                    "duree": "45",
                    "tri": "heure_salle",
                    "maintenant": "1",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Revenir à maintenant", response.get_data(as_text=True))
        self.assertEqual(
            read_snapshot()["request"]["date"],
            dt.datetime.now().date().isoformat(),
        )


if __name__ == "__main__":
    unittest.main()
