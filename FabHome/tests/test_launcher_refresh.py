"""Tests du rafraîchissement automatique des cartes du lanceur FabHome.

Le pilote Node exécute le vrai ``launcher.js`` sur un DOM minimal, avec un
fetch simulé et des minuteurs contrôlés. Les assertions portent sur :

- l'intervalle de 60 s et les seules routes existantes en GET ;
- l'onglet masqué (minuteur suspendu) et le tour unique au retour ;
- l'échec réseau : dernières valeurs gardées, ⚠️ discret, nouvel essai ;
- la discrétion : aucune réécriture quand rien ne change, panneau ouvert,
  focus et défilement conservés.
"""

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

NODE = shutil.which("node")
JS_DIR = APP_DIR / "tests" / "js"
LAUNCHER = APP_DIR / "static" / "js" / "launcher.js"
DRIVER = JS_DIR / "launcher_refresh_dom_check.js"

TOUR = [
    "POST /api/suite/apps/refresh",
    "GET /api/suite/updates",
    "GET /api/suite/apps",
    "GET /api/suite/notifications",
]


@unittest.skipUnless(NODE, "node introuvable : tests DOM ignorés")
class LauncherAutoRefreshTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        process = subprocess.run(
            [NODE, str(DRIVER), str(LAUNCHER)],
            cwd=str(APP_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if process.returncode != 0:
            raise AssertionError(
                "le pilote DOM a échoué (code %s) :\n%s"
                % (process.returncode, process.stderr)
            )
        cls.payload = json.loads(process.stdout)

    def test_intervalle_de_60_secondes_sans_depart_anticipe(self):
        initial = self.payload["initial"]
        self.assertEqual(initial["timers"], [60000])
        self.assertEqual(
            initial["calls"],
            ["GET /api/suite/updates", "GET /api/suite/notifications"],
        )
        self.assertTrue(initial["snapshot"]["warnHidden"])
        self.assertEqual(self.payload["beforeDue"]["calls"], [])
        self.assertEqual(self.payload["beforeDue"]["timers"], [1000])

    def test_un_tour_reutilise_les_routes_existantes(self):
        tour = self.payload["turn"]
        self.assertEqual(sorted(tour["calls"]), sorted(TOUR))
        self.assertEqual(
            tour["calls"].count("POST /api/suite/apps/refresh"), 1)
        self.assertEqual(
            tour["calls"].count("GET /api/suite/apps"), 1)
        self.assertEqual(
            tour["calls"].count("GET /api/suite/updates"), 1)
        self.assertEqual(
            tour["calls"].count("GET /api/suite/notifications"), 1)
        for appel in tour["calls"]:
            self.assertNotIn("refresh=1", appel)
        self.assertEqual(tour["timers"], [60000])

    def test_les_cartes_prennent_les_nouvelles_valeurs(self):
        snap = self.payload["turn"]["snapshot"]
        self.assertEqual(snap["label"], "En ligne")
        self.assertEqual(snap["version"], "v2.34.0")
        self.assertEqual(snap["online"], "1")
        self.assertIn("launchpad-status-success", snap["cardClass"])
        self.assertFalse(snap["badgeHidden"])
        self.assertEqual(snap["badgeText"], "Mise à jour disponible")
        self.assertIn("is-update_available", snap["badgeClass"])
        self.assertTrue(snap["warnHidden"])
        self.assertEqual(snap["warnText"], "")

    def test_valeurs_identiques_sans_reecriture_ni_perte_de_focus(self):
        identique = self.payload["identical"]
        self.assertEqual(sorted(identique["calls"]), sorted(TOUR))
        self.assertEqual(identique["labelWrites"], 0)
        self.assertEqual(identique["listReplacements"], 0)
        snap = identique["snapshot"]
        self.assertFalse(snap["bellPanelHidden"])
        self.assertTrue(snap["activeIsPanel"])
        self.assertEqual(snap["scrollTop"], 140)

    def test_notifications_changees_gardent_panneau_et_focus(self):
        change = self.payload["bellChanged"]
        self.assertEqual(change["listReplacements"], 1)
        snap = change["snapshot"]
        self.assertEqual(snap["bellCount"], "3")
        self.assertEqual(snap["bellItems"], 3)
        self.assertFalse(snap["bellPanelHidden"])
        self.assertTrue(snap["activeIsPanel"])
        self.assertEqual(snap["scrollTop"], 140)

    def test_onglet_masque_pause_puis_un_seul_tour_au_retour(self):
        vis = self.payload["visibility"]
        self.assertEqual(vis["timersWhileHidden"], [])
        self.assertEqual(vis["callsWhileHidden"], [])
        self.assertEqual(sorted(vis["callsOnReturn"]), sorted(TOUR))
        self.assertEqual(vis["timersAfterReturn"], [60000])
        self.assertEqual(vis["snapshot"]["version"], "v2.35.0")

    def test_echec_garde_les_valeurs_et_affiche_un_avertissement_discret(self):
        avant = self.payload["visibility"]["snapshot"]
        echec = self.payload["failure"]
        self.assertEqual(sorted(echec["calls"]), sorted(TOUR))
        apres = echec["snapshot"]
        for cle in ("label", "version", "online", "cardClass", "badgeText",
                    "badgeHidden", "badgeClass", "bellCount", "bellItems",
                    "headerLabel", "headerClasses"):
            self.assertEqual(apres[cle], avant[cle], cle)
        self.assertFalse(apres["warnHidden"])
        self.assertTrue(apres["warnText"].startswith("⚠️"))
        self.assertIn("prochain tour", apres["warnTitle"])
        self.assertFalse(apres["bellPanelHidden"])
        self.assertTrue(apres["activeIsPanel"])
        self.assertEqual(echec["timers"], [60000])

    def test_le_tour_suivant_reessaie_et_efface_l_avertissement(self):
        reprise = self.payload["recovery"]
        self.assertEqual(sorted(reprise["calls"]), sorted(TOUR))
        snap = reprise["snapshot"]
        self.assertTrue(snap["warnHidden"])
        self.assertEqual(snap["warnText"], "")
        self.assertEqual(snap["label"], "Hors ligne")
        self.assertEqual(snap["online"], "0")
        self.assertIn("launchpad-status-offline", snap["cardClass"])
        self.assertTrue(snap["badgeHidden"])
        self.assertEqual(snap["headerLabel"], "À jour")
        self.assertIn("is-up_to_date", snap["headerClasses"])
        self.assertEqual(reprise["timers"], [60000])

    def test_requete_figee_ne_bloque_pas_le_tour_suivant(self):
        avant = self.payload["recovery"]["snapshot"]
        bloque = self.payload["hang"]
        self.assertIn("GET /api/suite/apps", bloque["calls"])
        snap = bloque["snapshot"]
        for cle in ("label", "version", "online", "badgeText",
                    "badgeHidden", "bellCount", "bellItems"):
            self.assertEqual(snap[cle], avant[cle], cle)
        self.assertFalse(snap["warnHidden"])
        self.assertTrue(snap["warnText"].startswith("⚠️"))
        # Le tour est libéré et le suivant est planifié (60 s).
        self.assertEqual(bloque["timers"], [60000])
        reprise = self.payload["afterHang"]
        self.assertEqual(sorted(reprise["calls"]), sorted(TOUR))
        self.assertTrue(reprise["snapshot"]["warnHidden"])
        self.assertEqual(reprise["snapshot"]["pretgoVersion"], "v1.44.0")
        self.assertEqual(reprise["timers"], [60000])


class LauncherRefreshMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-launcher-refresh-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(
            cls._tmpdir, "fabhome_refresh.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmpdir, ignore_errors=True)
        for key, value in (("FABHOME_DB", cls._old_db),
                           ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _home(self):
        with patch("routes.launcher.get_pretgo_client") as factory:
            from fabsuite_core.pretgo_client import PretGoClient
            factory.return_value = PretGoClient("", "")
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.get_data(as_text=True))

    def test_indicateur_maquette_discret_et_accessible(self):
        body = self._home()
        indicateur = re.search(
            r'<span[^>]*class="lz-refresh-warn"[^>]*>', body)
        self.assertIsNotNone(indicateur, "indicateur ⚠️ absent du lanceur")
        balise = indicateur.group(0)
        self.assertIn('data-lz-refresh-warn', balise)
        self.assertIn('role="status"', balise)
        self.assertIn('aria-live="polite"', balise)
        self.assertIn("hidden", balise)

    def test_js_suspend_le_minuteur_et_utilise_les_routes_existantes(self):
        script = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn("HOME_REFRESH_MS = 60000", script)
        self.assertIn("visibilitychange", script)
        self.assertIn("document.visibilityState === 'hidden'", script)
        for route in ("/api/suite/apps", "/api/suite/updates",
                      "/api/suite/notifications",
                      "/api/suite/apps/refresh"):
            self.assertIn(route, script)
        # Le tour automatique ne crée aucune route : il réutilise les quatre
        # routes existantes (une seule lecture forcée de GitHub n'y figure pas).
        bloc = script.split("Rafraîchissement automatique des cartes")[1]
        self.assertNotIn("refresh=1", bloc)
        existantes = {
            "/api/suite/apps",
            "/api/suite/apps/refresh",
            "/api/suite/updates",
            "/api/suite/notifications",
        }
        routes = set(re.findall(r"['\"](/api/[a-z/-]+)['\"]", bloc))
        self.assertTrue(routes.issubset(existantes), routes)
        self.assertIn("/api/suite/apps/refresh", routes)
        self.assertIn("DELAI_REQUETE_MS = 8000", script)
        self.assertIn("cache: 'no-store'", script)
        self.assertIn("Actualisation indisponible", script)

    def test_css_avertissement_lisible_sans_mouvement(self):
        css = (APP_DIR / "static" / "css" / "launcher.css").read_text(
            encoding="utf-8")
        bloc = css.split(".lz-refresh-warn {", 1)[1].split("}", 1)[0]
        self.assertIn("color: #b45309", bloc)
        self.assertNotIn("animation", bloc)
        self.assertIn("body.lz-theme-dark .lz-refresh-warn", css)
        self.assertIn("#fbbf24", css)
        self.assertNotIn("@keyframes", css.split(".lz-refresh-warn", 1)[1]
                         .split("body.lz-theme-dark .lz-refresh-warn")[0])


if __name__ == "__main__":
    unittest.main()
