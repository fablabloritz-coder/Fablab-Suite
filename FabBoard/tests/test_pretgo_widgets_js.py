"""Rendu navigateur des widgets FabBoard « Tournée du jour » et « Menu ».

Le pilote Node injecte un payload PretGo dans le script du template, sans
réseau, et retourne le HTML produit. Les tests couvrent le bandeau de sélection
partielle, le repli sur cache, les états indisponibles, la semaine courante,
le jour courant et les allergènes/labels.
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
DRIVER = Path(__file__).resolve().parent / "js" / "pretgo_widgets_check.js"
NODE = shutil.which("node")
_CACHE = {}


def resultats():
    if "data" not in _CACHE:
        proc = subprocess.run(
            [NODE, str(DRIVER), str(APP / "templates" / "widgets")],
            cwd=str(APP),
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS PretGo a échoué (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        _CACHE["data"] = json.loads(proc.stdout)
    return _CACHE["data"]


@unittest.skipUnless(NODE, "node introuvable : rendu JS des widgets PretGo ignoré")
class PretGoWidgetsJsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.scenarios = resultats()

    def _html(self, nom):
        return self.scenarios[nom]["html"]

    # ── Tournée ───────────────────────────────────────────────
    def test_tournee_affiche_arrets_eleves_et_compteur(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertEqual(scenario["count"], "1 / 2")
        self.assertIn("L120", scenario["html"])
        self.assertIn("DUPONT Marie", scenario["html"])
        self.assertIn("Calculatrice", scenario["html"])
        self.assertEqual(scenario["appelsFetch"], 1)

    def test_tournee_selection_partielle_est_visible(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertFalse(scenario["partialHidden"])
        self.assertIn("Sélection partielle", scenario["partialText"])
        self.assertIn("1 élève sur 2", scenario["partialText"])

    def test_tournee_horodatage_de_recuperation(self):
        scenario = self.scenarios["tournee_partielle"]
        self.assertIn("Dernière récupération", scenario["fetched"])

    def test_tournee_cache_conserve_la_donnee_et_affiche_son_age(self):
        scenario = self.scenarios["tournee_cache"]
        self.assertIn("Donnée en cache", scenario["state"])
        self.assertIn("2 min", scenario["state"])
        self.assertIn("L120", scenario["html"])
        self.assertTrue(scenario["partialHidden"])

    def test_tournee_indisponible_reste_sobre(self):
        scenario = self.scenarios["tournee_indisponible"]
        self.assertIn("Tournée indisponible", scenario["html"])
        self.assertIn("Indisponible", scenario["state"])
        self.assertIn("Aucune donnée reçue", scenario["fetched"])

    # ── Menus ─────────────────────────────────────────────────
    def test_menus_affiche_midi_soir_et_le_jour_courant(self):
        scenario = self.scenarios["menus_semaine"]
        self.assertIn("Midi", scenario["html"])
        self.assertIn("Soir", scenario["html"])
        self.assertIn("is-today", scenario["html"])
        self.assertFalse(scenario["todayHidden"])
        self.assertIn("Semaine du", scenario["week"])
        self.assertEqual(scenario["appelsFetch"], 1)

    def test_menus_affiche_allergenes_et_labels(self):
        html = self._html("menus_semaine")
        self.assertIn("Arachides", html)
        self.assertIn("Produits locaux", html)
        self.assertIn("pm-tag allergen", html)
        self.assertIn("pm-tag quality", html)

    def test_menus_ne_montre_jamais_la_semaine_suivante(self):
        html = self._html("menus_semaine")
        self.assertNotIn("2026-12-14", html)
        self.assertNotIn("14/12", html)
        self.assertNotIn("lundi 14", html)

    def test_menus_cinq_jours_complets_sans_semaine_suivante(self):
        scenario = self.scenarios["menus_semaine_longue"]
        html = scenario["html"]
        self.assertEqual(html.count('class="pm-day '), 5)
        self.assertIn("lundi", html)
        self.assertIn("vendredi", html)
        self.assertIn("Salade de lentilles vertes", html)
        self.assertIn("purée de pommes de terre maison", html)
        self.assertNotIn("NE DOIT PAS APPARAÎTRE", html)
        self.assertNotIn("2026-12-14", html)
        self.assertFalse(scenario["todayHidden"])

    def test_menus_cache_conserve_la_donnee_et_affiche_son_age(self):
        scenario = self.scenarios["menus_cache"]
        self.assertIn("Donnée en cache", scenario["state"])
        self.assertIn("5 min", scenario["state"])
        self.assertIn("Salade composée", scenario["html"])

    def test_menus_indisponible_reste_sobre(self):
        scenario = self.scenarios["menus_indisponible"]
        self.assertIn("Menus indisponibles", scenario["html"])
        self.assertIn("Jeton PretGo absent ou refusé", scenario["html"])
        self.assertIn("Indisponible", scenario["state"])


if __name__ == "__main__":
    unittest.main()
