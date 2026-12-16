"""Tests P42 : salles Pronote, champs déclarés, migration et paquets.

Aucun vrai Pronote n'est joignable ici : la lecture est testée sur des clients
factices, et l'écran sur des listes injectées. Les tests vérifient surtout
qu'aucune salle n'est inventée, que rien n'est perdu à la migration et qu'un
conflit de zone est signalé avant d'être appliqué.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"
os.environ["FABSUITE_PRONOTE_ENABLED"] = "1"

import database  # noqa: E402
import tournee_lib  # noqa: E402
from pronote_tournee import RoomListResult, read_pronote_rooms  # noqa: E402


class _FakeClient:
    def __init__(self, params=None, responses=None):
        self.parametres_utilisateur = params or {}
        self._responses = responses or {}
        self.calls = []

    def post(self, function, onglet=None, payload=None):
        self.calls.append((function, onglet, payload))
        if function in self._responses:
            response = self._responses[function]
            if isinstance(response, Exception):
                raise response
            return response
        raise RuntimeError("page inconnue")


class PronoteRoomsReaderTests(unittest.TestCase):
    def test_complete_list_is_read_from_parameters(self):
        client = _FakeClient(
            {"dataSec": {"data": {"listeSalles": [{"L": "L115"}, {"L": "V302"}, {"L": "G1"}]}}}
        )
        result = read_pronote_rooms(client)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.rooms, ["G1", "L115", "V302"])
        self.assertEqual(client.calls, [])

    def test_partial_list_returns_only_declared_rooms(self):
        client = _FakeClient({"listeSalles": [{"L": "L115"}]})
        result = read_pronote_rooms(client)
        self.assertEqual(result.rooms, ["L115"])

    def test_absent_list_explains_and_invents_nothing(self):
        result = read_pronote_rooms(_FakeClient({}))
        self.assertEqual(result.rooms, [])
        self.assertEqual(result.status, "empty")
        self.assertIn("Pronote", result.message)
        self.assertIn("déjà vues", result.message)

    def test_room_page_is_read_when_parameters_have_no_room_list(self):
        client = _FakeClient(
            {"listeOnglets": [{"L": "Salles de l'établissement", "N": 42}]},
            {"PageSalles": {"dataSec": {"data": {"listeSalles": [{"L": "Forum"}]}}}},
        )
        result = read_pronote_rooms(client)
        self.assertEqual(result.rooms, ["Forum"])
        self.assertEqual(client.calls[0][0], "PageSalles")


class DeclaredFieldsTests(unittest.TestCase):
    @staticmethod
    def _layout(rules):
        return tournee_lib.Layout(
            zones={
                "lobeau": tournee_lib.Zone(id="lobeau", nom="LOBEAU", mode="simple"),
                "vallin": tournee_lib.Zone(id="vallin", nom="VALLIN", mode="simple"),
            },
            rules=rules,
            default_zone="admin",
            default_name="Cas particuliers",
        )

    def test_number_and_floor_modes_read_declared_fields(self):
        layout = self._layout(
            [
                tournee_lib.RoomRule(
                    "L211", "lobeau", batiment="LOBEAU", etage="2", numero="211"
                ),
                tournee_lib.RoomRule(
                    "L115", "lobeau", batiment="LOBEAU", etage="1", numero="115"
                ),
                tournee_lib.RoomRule(
                    "G1", "lobeau", batiment="GÉOMÈTRES", numero="1"
                ),
                tournee_lib.RoomRule(
                    "L301", "lobeau", batiment="LOBEAU", etage="3", numero="301"
                ),
                tournee_lib.RoomRule("Forum", "lobeau", batiment="Cas particuliers"),
            ]
        )
        simple = sorted(
            ["L211", "L115", "G1", "Forum"],
            key=lambda room: tournee_lib._room_sequence_key(
                room, tournee_lib._explicit_rule(layout, room)
            ),
        )
        self.assertEqual(simple, ["G1", "L115", "L211", "Forum"])
        # G1 déclare le numéro 1 : il passe avant L115 (115) et L211 (211).
        floors = sorted(
            ["L211", "L115", "G1", "Forum", "L301"],
            key=lambda room: tournee_lib._room_floor_key(
                room, tournee_lib._explicit_rule(layout, room)
            ),
        )
        # G1 sans étage déclaré garde l'ancienne lecture (1), puis L115 (1),
        # L211 (2), L301 (3) et Forum sans chiffre en dernier.
        self.assertEqual(floors, ["G1", "L115", "L211", "L301", "Forum"])

    def test_room_without_declared_building_keeps_the_old_name_reading(self):
        self.assertEqual(tournee_lib._room_sequence_key("V302"), (0, 302, "", "v302"))
        # Ancienne lecture : étage 3 puis salle 2, avant L115 (étage 1).
        self.assertLess(
            tournee_lib._room_floor_key("L115"),
            tournee_lib._room_floor_key("V302"),
        )
        self.assertGreater(
            tournee_lib._room_floor_key("Forum"),
            tournee_lib._room_floor_key("V302"),
        )

    def test_declared_number_overrides_the_number_in_the_name(self):
        rule = tournee_lib.RoomRule("L115", "lobeau", batiment="LOBEAU", numero="7")
        self.assertEqual(tournee_lib._room_sequence_key("L115", rule)[:2], (0, 7))


class MigrationTests(unittest.TestCase):
    def test_version_two_migration_keeps_zones_manual_order_and_default(self):
        data = {
            "version": 2,
            "zones": [
                {"id": "lobeau", "nom": "LOBEAU", "mode": "etage", "ordre": 10},
                {"id": "vallin", "nom": "VALLIN", "mode": "simple", "ordre": 20},
            ],
            "salles": [
                {"motif": "L115", "zone": "lobeau", "ordre": 7},
                {"motif": "V302", "zone": "vallin"},
                {"motif": "Forum", "zone": "admin"},
            ],
            "defaut": {"zone": "admin", "nom": "Cas particuliers"},
        }
        layout = tournee_lib.parse_layout(data)
        self.assertEqual(layout.version, 2)
        self.assertEqual(layout.rules[0].ordre, 7)
        self.assertEqual(layout.default_name, "Cas particuliers")
        self.assertEqual(layout.zones["lobeau"].mode, "etage")

        applied = tournee_lib.apply_building_proposals(layout)
        self.assertEqual(applied, 3)
        self.assertEqual(layout.rules[0].batiment, "LOBEAU")
        self.assertEqual(layout.rules[1].batiment, "VALLIN")
        self.assertEqual(layout.rules[2].batiment, "Cas particuliers")
        self.assertEqual(layout.rules[0].ordre, 7)
        self.assertEqual(layout.zones["lobeau"].mode, "etage")
        self.assertEqual(
            tournee_lib.layout_to_dict(layout)["version"],
            tournee_lib.LAYOUT_VERSION,
        )

    def test_building_proposal_is_a_proposition_not_a_silent_write(self):
        data = {
            "version": 2,
            "zones": [{"id": "lobeau", "nom": "LOBEAU", "mode": "simple"}],
            "salles": [{"motif": "L115", "zone": "lobeau", "ordre": 3}],
            "defaut": {"zone": "admin", "nom": "Cas particuliers"},
        }
        layout = tournee_lib.parse_layout(data)
        self.assertEqual(layout.rules[0].batiment, "")
        self.assertEqual(tournee_lib.proposed_building("L115"), "LOBEAU")
        self.assertEqual(tournee_lib.proposed_building("Forum"), "Cas particuliers")
        self.assertEqual(tournee_lib.proposed_building("X9"), "")

    def test_exact_room_rule_wins_over_an_old_wildcard(self):
        layout = tournee_lib.Layout(
            zones={
                "lobeau": tournee_lib.Zone(id="lobeau", nom="LOBEAU", mode="simple"),
                "vallin": tournee_lib.Zone(id="vallin", nom="VALLIN", mode="simple"),
            },
            rules=[
                tournee_lib.RoomRule("L1*", "lobeau"),
                tournee_lib.RoomRule("L115", "vallin", batiment="VALLIN"),
            ],
            default_zone="admin",
            default_name="Cas particuliers",
        )
        self.assertEqual(tournee_lib.zone_for_room("L115", layout).id, "vallin")
        tournee_lib.set_room_details(layout, "L115", etage="1")
        self.assertEqual(tournee_lib.zone_for_room("L115", layout).id, "vallin")
        self.assertEqual(tournee_lib.zone_conflicts(layout, ["L115"], "lobeau")[0]["zone"], "VALLIN")

    def test_declared_fields_sort_even_without_a_declared_building(self):
        rule = tournee_lib.RoomRule("Forum", "lobeau", etage="2", numero="15")
        self.assertEqual(tournee_lib._room_sequence_key("Forum", rule)[:2], (0, 15))
        self.assertEqual(tournee_lib._room_floor_key("Forum", rule)[:5], (0, 0, 2, "2", 0))

    def test_migration_creates_rules_for_rooms_never_seen(self):
        layout = tournee_lib.Layout(
            zones={
                "lobeau": tournee_lib.Zone(id="lobeau", nom="LOBEAU", mode="simple")
            },
            rules=[tournee_lib.RoomRule("L115", "lobeau", ordre=7)],
            default_zone="admin",
            default_name="Cas particuliers",
        )
        rooms = ["L115", "V302", "G1", "Forum"]
        applied = tournee_lib.apply_building_proposals(layout, rooms)
        self.assertEqual(applied, 4)
        rules = {rule.motif: rule for rule in layout.rules}
        self.assertEqual(len(rules), 4)
        self.assertEqual(rules["L115"].ordre, 7)
        self.assertEqual(rules["V302"].batiment, "VALLIN")
        self.assertEqual(rules["Forum"].zone, "admin")

    def test_zone_conflict_reports_other_real_zone_only(self):
        layout = tournee_lib.Layout(
            zones={
                "lobeau": tournee_lib.Zone(id="lobeau", nom="LOBEAU", mode="simple"),
                "vallin": tournee_lib.Zone(id="vallin", nom="VALLIN", mode="simple"),
            },
            rules=[tournee_lib.RoomRule("L115", "lobeau")],
            default_zone="admin",
            default_name="Cas particuliers",
        )
        conflicts = tournee_lib.zone_conflicts(layout, ["L115"], "vallin")
        self.assertEqual(conflicts, [{"salle": "L115", "zone": "LOBEAU"}])
        self.assertEqual(tournee_lib.zone_conflicts(layout, ["L115"], "admin"), [])

    def test_bulk_details_keep_manual_order(self):
        layout = tournee_lib.Layout(
            zones={"lobeau": tournee_lib.Zone(id="lobeau", nom="LOBEAU")},
            rules=[tournee_lib.RoomRule("L115", "lobeau", ordre=7)],
            default_zone="admin",
            default_name="Cas particuliers",
        )
        tournee_lib.set_room_details(layout, "L115", batiment="LOBEAU", etage="1")
        self.assertEqual(layout.rules[0].ordre, 7)
        self.assertEqual(layout.rules[0].etage, "1")


class TourneeRoomsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-rooms-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module
        from access_support import enable_auto_access
        enable_auto_access(app_module.app)

        app_module.app.config.update(TESTING=True, SECRET_KEY="test-rooms")
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        from tournee_service import clear_cache

        clear_cache()
        database.set_setting(tournee_lib.LAYOUT_DB_KEY, "")
        database.set_setting(tournee_lib.MIGRATION_DECISION_KEY, "")
        database.set_setting("tournee_pronote_salles_cache", "")
        self.admin = self.app.test_client()
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["must_change_password"] = False
        fake_tournee = {
            "rooms_seen": ["L115"],
            "count": 1,
            "rows": [],
            "date": "2026-12-07",
            "at": "10:30",
        }
        self._tournee = mock.patch(
            "routes.tournee.get_tournee", return_value=fake_tournee
        )
        self._tournee.start()
        self.addCleanup(self._tournee.stop)

    def _mock_rooms(self, rooms, status="ok", message=""):
        patcher = mock.patch(
            "routes.tournee.get_pronote_rooms",
            return_value=RoomListResult(rooms=list(rooms), status=status, message=message),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _layout(self, *, version=2, rules=None):
        data = {
            "version": version,
            "zones": [
                {"id": "lobeau", "nom": "LOBEAU", "mode": "simple", "ordre": 10},
                {"id": "vallin", "nom": "VALLIN", "mode": "simple", "ordre": 20},
            ],
            "salles": rules
            if rules is not None
            else [{"motif": "L115", "zone": "lobeau", "ordre": 7}],
            "defaut": {"zone": "admin", "nom": "Cas particuliers"},
        }
        database.set_setting(tournee_lib.LAYOUT_DB_KEY, json.dumps(data))

    def _layout_now(self):
        layout, _ = tournee_lib.read_layout(db_path=database.DATABASE_PATH)
        return layout

    def test_page_shows_all_pronote_rooms_with_checkboxes_and_message(self):
        self._layout()
        names = ["L115"] + [f"L{index}" for index in range(2, 293)]
        self._mock_rooms(names)

        response = self.admin.get("/tournee/etablissement")
        body = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("292 lues dans Pronote", body)
        self.assertIn('class="form-check-input room-select"', body)
        self.assertIn('name="salle_batiment"', body)
        self.assertIn("Tout sélectionner ce qui est filtré", body)
        self.assertIn("L292", body)

    def test_room_list_is_read_once_then_served_from_cache(self):
        self._layout()
        calls = []
        patcher = mock.patch(
            "routes.tournee.get_pronote_rooms",
            side_effect=lambda: (
                calls.append(1)
                or RoomListResult(rooms=["L115", "V302"], status="ok")
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.admin.get("/tournee/etablissement")
        self.admin.get("/tournee/etablissement")
        self.assertEqual(len(calls), 1)

    def test_page_explains_when_pronote_list_is_unavailable(self):
        self._layout()
        self._mock_rooms([], status="unavailable", message="Liste Pronote indisponible.")

        body = self.admin.get("/tournee/etablissement").get_data(as_text=True)

        self.assertIn("Liste Pronote indisponible.", body)
        self.assertIn("L115", body)

    def test_migration_panel_then_apply_keeps_manual_order(self):
        self._layout(version=2)
        self._mock_rooms(["L115"])

        body = self.admin.get("/tournee/etablissement").get_data(as_text=True)
        self.assertIn("Bâtiments proposés pour vos salles existantes", body)

        response = self.admin.post(
            "/tournee/etablissement", data={"action": "apply_migration"}
        )
        self.assertEqual(response.status_code, 302)
        layout = self._layout_now()
        self.assertEqual(layout.version, 3)
        self.assertEqual(layout.rules[0].batiment, "LOBEAU")
        self.assertEqual(layout.rules[0].ordre, 7)

    def test_migration_panel_survives_an_ordinary_save(self):
        self._layout(version=2)
        self._mock_rooms(["L115"])

        self.admin.post(
            "/tournee/etablissement",
            data={
                "action": "save_config",
                "etablissement": "Lycée Henri Loritz",
                "defaut_nom": "Cas particuliers",
                "zone_id": "lobeau",
                "zone_nom": "LOBEAU",
                "zone_mode": "simple",
                "salle_nom": "L115",
                "salle_zone": "lobeau",
                "salle_batiment": "",
                "salle_etage": "",
                "salle_numero": "",
            },
        )
        body = self.admin.get("/tournee/etablissement").get_data(as_text=True)
        self.assertIn("Bâtiments proposés pour vos salles existantes", body)

    def test_bulk_apply_sets_building_and_floor(self):
        self._layout()
        self._mock_rooms(["L115", "L211", "L212"])

        self.admin.post(
            "/tournee/etablissement",
            data={
                "action": "bulk_apply",
                "salles": json.dumps(["L211", "L212"]),
                "bulk_batiment": "LOBEAU",
                "bulk_etage": "2",
            },
        )
        layout = self._layout_now()
        rules = {rule.motif: rule for rule in layout.rules}
        self.assertEqual(rules["L211"].batiment, "LOBEAU")
        self.assertEqual(rules["L211"].etage, "2")
        self.assertEqual(rules["L212"].batiment, "LOBEAU")
        self.assertEqual(rules["L115"].ordre, 7)

    def test_bulk_zone_conflict_is_refused_until_confirmed(self):
        self._layout()
        self._mock_rooms(["L115", "V302"])

        response = self.admin.post(
            "/tournee/etablissement",
            data={
                "action": "bulk_apply",
                "salles": json.dumps(["L115"]),
                "bulk_zone": "vallin",
            },
            follow_redirects=True,
        )
        body = response.get_data(as_text=True)
        self.assertIn("déjà dans une autre zone", body)
        self.assertEqual(self._layout_now().rules[0].zone, "lobeau")

        self.admin.post(
            "/tournee/etablissement",
            data={
                "action": "bulk_apply",
                "salles": json.dumps(["L115"]),
                "bulk_zone": "vallin",
                "confirmer": "1",
            },
        )
        layout = self._layout_now()
        self.assertEqual(layout.rules[0].zone, "vallin")
        self.assertEqual(layout.rules[0].ordre, 7)


if __name__ == "__main__":
    unittest.main()
