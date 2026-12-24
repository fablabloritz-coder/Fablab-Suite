"""Tests de l'API inter-apps Pronote de PretGo.

Les donnees Pronote sont injectees : aucun reseau, aucun compte reel. Les tests
couvrent le rendu des deux endpoints, le jeton partage, le cache hebdomadaire,
la semaine courante uniquement, le droit manquant et Pronote injoignable.
"""

from __future__ import annotations

import datetime as dt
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
import menus_service  # noqa: E402
import pronote_menus  # noqa: E402
import tournee_service  # noqa: E402


class ApiPronoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-api-pronote-")
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        database.DATA_DIR = cls._tmpdir
        database.DATABASE_PATH = os.path.join(cls._tmpdir, "test.db")
        database.init_db()

        import app as app_module

        cls._orig_config = {
            key: app_module.app.config[key]
            for key in ("TESTING", "SECRET_KEY", "PRETGO_API_TOKEN")
            if key in app_module.app.config
        }
        app_module.app.config.update(
            TESTING=True,
            SECRET_KEY="test-api-pronote",
            PRETGO_API_TOKEN="jeton-suite-test",
        )
        cls.app = app_module.app

    @classmethod
    def tearDownClass(cls):
        for key in ("TESTING", "SECRET_KEY", "PRETGO_API_TOKEN"):
            if key in cls._orig_config:
                cls.app.config[key] = cls._orig_config[key]
            else:
                cls.app.config.pop(key, None)
        database.DATA_DIR = cls._orig_data
        database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def setUp(self):
        from tournee_lib import LAYOUT_DB_KEY

        tournee_service.clear_cache()
        menus_service.clear_cache()
        self.client = self.app.test_client()
        self.headers = {"Authorization": "Bearer jeton-suite-test"}
        self._layout_dir = tempfile.mkdtemp(prefix="pretgo-api-layout-")
        self._layout_path = os.path.join(self._layout_dir, "etablissement.json")
        self.addCleanup(shutil.rmtree, self._layout_dir, True)
        conn = database.get_db()
        try:
            conn.execute(
                "DELETE FROM parametres WHERE cle IN (?, ?, ?)",
                (
                    LAYOUT_DB_KEY,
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
    def _report():
        return {
            "date": "2026-12-07",
            "at": "10:30",
            "sort_mode": "heure_salle",
            "count": 2,
            "total": 4,
            "truncated": True,
            "tournee_count": 2,
            "stops": [
                {
                    "start": "10:15",
                    "end": "11:10",
                    "room": "B2",
                    "students": [
                        {
                            "name": "MARTIN Paul",
                            "class": "502",
                            "materiel": ["Clé USB"],
                            "status": "en_cours",
                            "retard_heures": 2.0,
                        }
                    ],
                },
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
                            "retard_heures": 48.0,
                        }
                    ],
                },
            ],
            "pause": [],
            "eps": [],
            "personnel": [],
            "no_course": [],
            "unresolved": [],
            "pronote_requests": 7,
        }

    @staticmethod
    def _menus():
        return {
            "week_start": "2026-12-07",
            "week_end": "2026-12-13",
            "source": "PageMenus",
            "days": [
                {
                    "date": "2026-12-07",
                    "weekday": "lundi",
                    "meals": [
                        {
                            "kind": "midi",
                            "label": "Déjeuner",
                            "dishes": [
                                {
                                    "category": "Entrée",
                                    "items": [
                                        {
                                            "name": "Salades composées",
                                            "allergens": ["Arachides"],
                                            "quality_labels": ["Produits locaux"],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "kind": "soir",
                            "label": "Dîner",
                            "dishes": [
                                {
                                    "category": "Plat",
                                    "items": [
                                        {
                                            "name": "Poisson à la bordelaise",
                                            "allergens": ["Poissons"],
                                            "quality_labels": [],
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                }
            ],
        }

    def test_tournee_returns_the_report_payload(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_tournee", return_value=self._report()
        ) as get:
            response = self.client.get(
                "/api/fabsuite/tournee"
                "?date=2026-12-07&time=10:30&tri=heure_salle",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["Content-Type"].startswith("application/json"))
        self.assertIn("no-store", response.headers["Cache-Control"])
        payload = response.get_json()
        self.assertEqual(payload, self._report())
        self.assertEqual(payload["stops"][0]["room"], "B2")
        self.assertEqual(payload["sort_mode"], "heure_salle")
        get.assert_called_once_with(
            database.DATABASE_PATH,
            dt.date(2026, 12, 7),
            dt.time(10, 30),
            tournee_minutes=45,
            cache_only=True,
        )

    def test_tournee_accepts_an_explicit_day_window(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_tournee", return_value=self._report()
        ) as get:
            response = self.client.get(
                "/api/fabsuite/tournee"
                "?date=2026-12-07&time=10:30&debut=08:00&fin=12:00",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 200)
        get.assert_called_once_with(
            database.DATABASE_PATH,
            dt.date(2026, 12, 7),
            dt.time(10, 30),
            tournee_minutes=45,
            cache_only=True,
            day_start=dt.time(8, 0),
            day_end=dt.time(12, 0),
        )

    def test_tournee_sorts_and_reports_the_used_mode(self):
        from routes import api_pronote

        report = self._report()
        report["stops"] = list(reversed(report["stops"]))
        with mock.patch.object(api_pronote, "get_tournee", return_value=report):
            response = self.client.get(
                "/api/fabsuite/tournee"
                "?date=2026-12-07&time=10:30&tri=salle",
                headers=self.headers,
            )

        payload = response.get_json()
        self.assertEqual(payload["sort_mode"], "salle")
        rooms = [stop["room"] for stop in payload["stops"]]
        self.assertEqual(rooms, ["B2", "L120"])

    def test_tournee_without_layout_reports_the_default_mode(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_tournee", return_value=self._report()
        ):
            response = self.client.get(
                "/api/fabsuite/tournee"
                "?date=2026-12-07&time=10:30&tri=etablissement",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["sort_mode"], "heure_salle")

    def test_tournee_unavailable_returns_a_json_503(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote,
            "get_tournee",
            side_effect=tournee_service.TourneeUnavailable(
                "Pronote injoignable, tournée indisponible."
            ),
        ):
            response = self.client.get(
                "/api/fabsuite/tournee", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertEqual(payload["code"], "tournee_unavailable")
        self.assertIn("Pronote injoignable", payload["error"])

    def test_tournee_unexpected_error_is_a_json_503(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_tournee", side_effect=RuntimeError("boom")
        ):
            response = self.client.get(
                "/api/fabsuite/tournee", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["code"], "tournee_unavailable")
        self.assertNotIn("boom", response.get_data(as_text=True))

    def test_menus_unexpected_error_is_a_json_503(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_menus", side_effect=RuntimeError("boom")
        ):
            response = self.client.get(
                "/api/fabsuite/menus", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["code"], "menus_unavailable")
        self.assertNotIn("boom", response.get_data(as_text=True))

    def test_tournee_never_leaks_a_pronote_password(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_tournee", return_value=self._report()
        ), mock.patch.dict(
            os.environ, {"PRONOTE_PASSWORD": "mot-de-passe-interdit"}
        ):
            response = self.client.get(
                "/api/fabsuite/tournee", headers=self.headers
            )

        self.assertNotIn("mot-de-passe-interdit", response.get_data(as_text=True))

    def test_missing_or_wrong_token_is_refused(self):
        from routes import api_pronote

        with mock.patch.object(api_pronote, "get_tournee") as get:
            missing = self.client.get("/api/fabsuite/tournee")
            wrong = self.client.get(
                "/api/fabsuite/tournee",
                headers={"X-FabSuite-Token": "mauvais-jeton"},
            )

        self.assertEqual(missing.status_code, 401)
        self.assertEqual(missing.get_json()["code"], "unauthorized")
        self.assertIn("Bearer", missing.headers["WWW-Authenticate"])
        self.assertEqual(wrong.status_code, 401)
        get.assert_not_called()

    def test_missing_server_token_only_warns_at_startup(self):
        from routes import api_pronote

        fake_app = mock.Mock()
        fake_app.config = {"PRETGO_API_TOKEN": ""}
        fake_app.logger = mock.Mock()
        with mock.patch.dict(os.environ, {"PRETGO_API_TOKEN": ""}, clear=False):
            emitted = api_pronote.warn_if_token_missing(fake_app)

        self.assertTrue(emitted)
        fake_app.logger.warning.assert_called_once()
        args = fake_app.logger.warning.call_args.args
        self.assertIn("503", args[0])
        self.assertIn("PRETGO_API_TOKEN", args)

    def test_present_server_token_does_not_warn(self):
        from routes import api_pronote

        fake_app = mock.Mock()
        fake_app.config = {"PRETGO_API_TOKEN": "jeton-present"}
        fake_app.logger = mock.Mock()

        emitted = api_pronote.warn_if_token_missing(fake_app)

        self.assertFalse(emitted)
        fake_app.logger.warning.assert_not_called()

    def test_missing_server_token_disables_the_api(self):
        from routes import api_pronote

        with mock.patch.dict(self.app.config, {"PRETGO_API_TOKEN": ""}):
            response = self.client.get(
                "/api/fabsuite/menus", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["code"], "api_not_configured")
        self.assertIn("PRETGO_API_TOKEN", response.get_json()["error"])

    def test_menus_returns_the_current_week_payload(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote, "get_menus", return_value=self._menus()
        ) as get:
            response = self.client.get(
                "/api/fabsuite/menus?week=2026-12-14", headers=self.headers
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), self._menus())
        get.assert_called_once_with()

    def test_menus_forbidden_returns_a_json_403(self):
        from routes import api_pronote
        from pronote_config import PRONOTE_SETTINGS_PATH

        with mock.patch.object(
            api_pronote,
            "get_menus",
            side_effect=pronote_menus.MenusAccessDenied(
                pronote_menus.MENU_FORBIDDEN_MESSAGE
            ),
        ):
            response = self.client.get(
                "/api/fabsuite/menus", headers=self.headers
            )

        self.assertEqual(response.status_code, 403)
        payload = response.get_json()
        self.assertEqual(payload["code"], "menu_forbidden")
        self.assertIn("consulter le menu", payload["error"])
        self.assertEqual(payload["config_url"], PRONOTE_SETTINGS_PATH)
        self.assertNotIn("Droit insuffisant", payload["error"])
        self.assertNotIn("Traceback", response.get_data(as_text=True))

    def test_menus_unavailable_returns_a_json_503(self):
        from routes import api_pronote

        with mock.patch.object(
            api_pronote,
            "get_menus",
            side_effect=pronote_menus.MenusUnavailable(
                "Pronote injoignable, menus indisponibles."
            ),
        ):
            response = self.client.get(
                "/api/fabsuite/menus", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["code"], "pronote_unavailable")

    def test_menus_empty_week_is_a_200(self):
        from routes import api_pronote

        empty = {
            "week_start": "2026-12-07",
            "week_end": "2026-12-13",
            "days": [],
            "source": "PageMenus",
        }
        with mock.patch.object(api_pronote, "get_menus", return_value=empty):
            response = self.client.get(
                "/api/fabsuite/menus", headers=self.headers
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["days"], [])

    def test_menus_requires_the_shared_token(self):
        response = self.client.get("/api/fabsuite/menus")
        self.assertEqual(response.status_code, 401)

    def test_tournee_api_reads_the_saved_snapshot_without_pronote(self):
        from tournee_snapshot import save_snapshot

        save_snapshot(
            self._report(),
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            tournee_minutes=45,
        )
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Le widget ne doit pas appeler Pronote."),
        ):
            response = self.client.get(
                "/api/fabsuite/tournee?date=2026-12-07&time=10:30",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["date"], "2026-12-07")
        self.assertEqual(payload["stops"][0]["room"], "B2")

    def test_tournee_api_expose_la_fiche_annuaire_des_eleves(self):
        from tournee_snapshot import save_snapshot

        conn = database.get_db()
        try:
            conn.execute("DELETE FROM personnes")
            pid = conn.execute(
                "INSERT INTO personnes "
                "(nom, prenom, categorie, classe, actif, annuaire_id) "
                "VALUES ('MARTIN', 'Paul', 'eleve', '502', 1, 'h-9001')"
            ).lastrowid
            conn.commit()
        finally:
            conn.close()
        self.addCleanup(self._nettoyer_personnes)

        save_snapshot(
            self._report(),
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            tournee_minutes=45,
        )
        report_avec_cle = self._report()
        report_avec_cle["stops"][0]["students"] = [
            {"key": f"pretgo:{pid}", "name": "Ancien Nom", "class": "502",
             "materiel": ["Clé USB"], "status": "en_cours"}
        ]
        save_snapshot(
            report_avec_cle,
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            tournee_minutes=45,
        )
        reponse = self.client.get(
            "/api/fabsuite/tournee?date=2026-12-07&time=10:30",
            headers=self.headers,
        )
        self.assertEqual(reponse.status_code, 200)
        eleve = reponse.get_json()["stops"][0]["students"][0]
        self.assertEqual(eleve["fiche_id"], "h-9001")
        self.assertEqual(eleve["annuaire_id"], "h-9001")

    def _nettoyer_personnes(self):
        conn = database.get_db()
        try:
            conn.execute("DELETE FROM personnes")
            conn.commit()
        finally:
            conn.close()

    def test_tournee_api_without_snapshot_does_not_call_pronote(self):
        with mock.patch.object(
            tournee_service,
            "_compute_with_timeout",
            side_effect=AssertionError("Le widget ne doit pas appeler Pronote."),
        ):
            response = self.client.get(
                "/api/fabsuite/tournee", headers=self.headers
            )

        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertEqual(payload["code"], "tournee_unavailable")
        self.assertIn("Aucune tournée enregistrée", payload["error"])


class MenusServiceTests(unittest.TestCase):
    def setUp(self):
        menus_service.clear_cache()

    @staticmethod
    def _payload(week_start):
        return {
            "week_start": week_start.isoformat(),
            "week_end": (week_start + dt.timedelta(days=6)).isoformat(),
            "days": [],
            "source": "PageMenus",
        }

    def test_one_request_per_week_then_cache(self):
        calls = []

        def fetch_week(week):
            calls.append(week)
            return self._payload(week)

        gateway = pronote_menus.MenusGateway(fetch_week=fetch_week)
        first = menus_service.get_menus(
            dt.date(2026, 12, 9), gateway_factory=lambda: gateway
        )
        second = menus_service.get_menus(
            dt.date(2026, 12, 10), gateway_factory=lambda: gateway
        )

        self.assertEqual(first, second)
        self.assertEqual(calls, [dt.date(2026, 12, 7)])
        self.assertEqual(first["week_start"], "2026-12-07")

    def test_next_week_uses_a_new_cache_key(self):
        calls = []
        gateway = pronote_menus.MenusGateway(
            fetch_week=lambda week: calls.append(week) or self._payload(week)
        )

        menus_service.get_menus(
            dt.date(2026, 12, 7), gateway_factory=lambda: gateway
        )
        menus_service.get_menus(
            dt.date(2026, 12, 14), gateway_factory=lambda: gateway
        )

        self.assertEqual(calls, [dt.date(2026, 12, 7), dt.date(2026, 12, 14)])

    def test_monday_midnight_and_sunday_evening_share_one_request(self):
        """Lundi 00:00 et dimanche 23:59 tombent dans la meme semaine ISO."""
        calls = []
        gateway = pronote_menus.MenusGateway(
            fetch_week=lambda week: calls.append(week) or self._payload(week)
        )

        lundi = menus_service.get_menus(
            dt.date(2026, 12, 7), gateway_factory=lambda: gateway
        )
        dimanche = menus_service.get_menus(
            dt.date(2026, 12, 13), gateway_factory=lambda: gateway
        )

        self.assertEqual(lundi["week_start"], "2026-12-07")
        self.assertEqual(dimanche["week_start"], "2026-12-07")
        self.assertEqual(calls, [dt.date(2026, 12, 7)])

    def test_sunday_evening_then_monday_midnight_starts_a_new_week(self):
        """Le passage de semaine change la cle et ne fait qu'une requete."""
        calls = []
        gateway = pronote_menus.MenusGateway(
            fetch_week=lambda week: calls.append(week) or self._payload(week)
        )

        dimanche = menus_service.get_menus(
            dt.date(2026, 12, 13), gateway_factory=lambda: gateway
        )
        lundi = menus_service.get_menus(
            dt.date(2026, 12, 14), gateway_factory=lambda: gateway
        )
        mardi = menus_service.get_menus(
            dt.date(2026, 12, 15), gateway_factory=lambda: gateway
        )

        self.assertEqual(dimanche["week_start"], "2026-12-07")
        self.assertEqual(lundi["week_start"], "2026-12-14")
        self.assertEqual(mardi["week_start"], "2026-12-14")
        self.assertEqual(calls, [dt.date(2026, 12, 7), dt.date(2026, 12, 14)])

    def test_cache_is_lost_when_the_pretgo_process_restarts(self):
        """Le cache est en memoire : un redemarrage refait une requete."""
        calls = []
        gateway = pronote_menus.MenusGateway(
            fetch_week=lambda week: calls.append(week) or self._payload(week)
        )

        menus_service.get_menus(
            dt.date(2026, 12, 7), gateway_factory=lambda: gateway
        )
        menus_service.clear_cache()
        menus_service.get_menus(
            dt.date(2026, 12, 7), gateway_factory=lambda: gateway
        )

        self.assertEqual(calls, [dt.date(2026, 12, 7), dt.date(2026, 12, 7)])


class MenuParsingTests(unittest.TestCase):
    class FakeClient:
        def __init__(self, response):
            self.response = response
            self.calls = []

        def post(self, page, tab, payload):
            self.calls.append((page, tab, payload))
            if isinstance(self.response, Exception):
                raise self.response
            return self.response

    @staticmethod
    def _raw():
        return {
            "dataSec": {
                "data": {
                    "ListeAllergenes": [
                        {"N": "1", "L": "Arachides"},
                        {"N": "2", "L": "Lait"},
                    ],
                    "Listelabels": [
                        {"N": "10", "L": "Produits locaux"},
                        {"N": "11", "L": "Fait maison - Recette du chef"},
                    ],
                    "ListeJours": [
                        {
                            "Date": {"V": "07/12/2026 0:0:0"},
                            "ListeRepas": [
                                {
                                    "G": 0,
                                    "L": "DÉJEUNER",
                                    "ListePlats": [
                                        {
                                            "G": 0,
                                            "ListeAliments": [
                                                {
                                                    "L": "Salades composées",
                                                    "listeAllergenesAlimentaire": [
                                                        {"N": "1"},
                                                        {"L": "Moutarde"},
                                                    ],
                                                    "listeLabelsAlimentaires": [
                                                        {"N": "10"}
                                                    ],
                                                },
                                                {
                                                    "L": "Crudités",
                                                    "listeAllergenesAlimentaire": [],
                                                    "listeLabelsAlimentaires": [],
                                                },
                                            ],
                                        },
                                        {
                                            "G": 1,
                                            "ListeAliments": [
                                                {
                                                    "L": "Steak haché",
                                                    "listeAllergenesAlimentaire": [
                                                        {"N": "2"}
                                                    ],
                                                    "listeLabelsAlimentaires": [
                                                        {"N": "11"}
                                                    ],
                                                }
                                            ],
                                        },
                                    ],
                                },
                                {
                                    "G": 1,
                                    "L": "DÎNER",
                                    "ListePlats": [
                                        {
                                            "G": 4,
                                            "ListeAliments": [
                                                {"L": "Fruit de saison"}
                                            ],
                                        }
                                    ],
                                },
                            ],
                        },
                        {
                            "Date": {"V": "14/12/2026 0:0:0"},
                            "ListeRepas": [
                                {
                                    "G": 0,
                                    "L": "DÉJEUNER",
                                    "ListePlats": [
                                        {
                                            "G": 1,
                                            "ListeAliments": [
                                                {"L": "Hors semaine"}
                                            ],
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                }
            }
        }

    def test_page_menus_request_is_unchanged(self):
        client = self.FakeClient(self._raw())

        pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 9))

        page, tab, payload = client.calls[0]
        self.assertEqual(page, "PageMenus")
        self.assertEqual(tab, 10)
        self.assertEqual(payload, {"date": {"_T": 7, "V": "7/12/2026 0:0:0"}})

    def test_meals_categories_allergens_and_labels(self):
        client = self.FakeClient(self._raw())

        week = pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 9))

        self.assertEqual(week["week_start"], "2026-12-07")
        self.assertEqual(week["week_end"], "2026-12-13")
        self.assertEqual(len(week["days"]), 1)
        day = week["days"][0]
        self.assertEqual(day["weekday"], "lundi")
        self.assertEqual([meal["kind"] for meal in day["meals"]], ["midi", "soir"])
        lunch = day["meals"][0]
        self.assertEqual(lunch["label"], "DÉJEUNER")
        self.assertEqual(
            [dish["category"] for dish in lunch["dishes"]],
            ["Entrée", "Plat"],
        )
        starter = lunch["dishes"][0]["items"][0]
        self.assertEqual(starter["name"], "Salades composées")
        self.assertEqual(starter["allergens"], ["Arachides", "Moutarde"])
        self.assertEqual(starter["quality_labels"], ["Produits locaux"])
        main = lunch["dishes"][1]["items"][0]
        self.assertEqual(main["allergens"], ["Lait"])
        self.assertEqual(
            main["quality_labels"], ["Fait maison - Recette du chef"]
        )
        self.assertEqual(day["meals"][1]["dishes"][0]["category"], "Dessert")

    def test_other_week_days_are_ignored(self):
        client = self.FakeClient(self._raw())

        week = pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 7))

        dates = [day["date"] for day in week["days"]]
        self.assertEqual(dates, ["2026-12-07"])

    def test_missing_right_uses_the_validated_message(self):
        client = self.FakeClient(
            {
                "dataSec": {
                    "Signature": {
                        "Erreur": True,
                        "MessageErreur": "Droit insuffisant",
                    }
                }
            }
        )

        with self.assertRaises(pronote_menus.MenusAccessDenied) as caught:
            pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 7))

        self.assertEqual(str(caught.exception), pronote_menus.MENU_FORBIDDEN_MESSAGE)
        self.assertIn("consulter le menu", str(caught.exception))
        self.assertIn("Connexion Pronote", str(caught.exception))
        self.assertNotIn("Droit insuffisant", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 300)
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(caught.exception.code, "menu_forbidden")

    def test_network_error_becomes_a_clear_unavailable_error(self):
        client = self.FakeClient(RuntimeError("connexion refusee"))

        with self.assertRaises(pronote_menus.MenusUnavailable) as caught:
            pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 7))

        self.assertEqual(
            str(caught.exception),
            pronote_menus.UNAVAILABLE_MESSAGE,
        )
        self.assertIn(
            "/admin/reglages#section-pronote", str(caught.exception)
        )
        self.assertNotIn("connexion refusee", str(caught.exception))

    def test_empty_week_is_not_an_error(self):
        client = self.FakeClient({"dataSec": {"data": {"ListeJours": []}}})

        week = pronote_menus.fetch_menu_week(client, dt.date(2026, 12, 7))

        self.assertEqual(week["days"], [])
        self.assertEqual(week["source"], "PageMenus")


if __name__ == "__main__":
    unittest.main()
