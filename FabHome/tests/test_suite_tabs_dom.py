"""Test DOM de FabHome/static/js/suite-tabs.js (P52).

Le pilote Node simule les clics sur les tuiles d'applications et renvoie les
mesures ; les assertions vivent ici. Le comportement vise : un clic ramene
l'onglet deja ouvert, jamais deux onglets pour la meme application.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
SCRIPT = APP_DIR / "static" / "js" / "suite-tabs.js"
DRIVER = APP_DIR / "tests" / "js" / "suite_tabs_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test DOM ignoré")
class SuiteTabsDomTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (SCRIPT, DRIVER):
            if not path.is_file():
                raise AssertionError(f"fichier introuvable : {path}")
        process = subprocess.run(
            [NODE, str(DRIVER), str(SCRIPT)],
            cwd=str(APP_DIR),
            capture_output=True,
            text=True, encoding="utf-8",
            timeout=60,
        )
        if process.returncode != 0:
            raise AssertionError(
                "le pilote DOM a échoué (code %s) :\n%s"
                % (process.returncode, process.stderr)
            )
        cls.payload = json.loads(process.stdout)

    def test_deux_clics_ouvrent_un_seul_onglet(self):
        mesure = self.payload["deuxClics"]
        self.assertEqual(mesure["ouvertures"], [["http://127.0.0.1:5000/", "fabsuite-pretgo"]])
        # Le second clic ramene l'onglet existant au lieu d'en ouvrir un autre.
        self.assertEqual(mesure["focus"], 1)
        self.assertEqual(mesure["preventDefault"], 2)

    def test_onglet_ferme_rouvre_au_clic_suivant(self):
        mesure = self.payload["ongletFerme"]
        self.assertEqual(mesure["ouvertures"], 2)
        # Aucun focus possible sur une fenetre fermee : on ouvre, sans erreur.
        self.assertEqual(mesure["focus"], 0)

    def test_modificateurs_et_clic_milieu_gardent_le_navigateur(self):
        mesures = self.payload["modificateurs"]
        for touche in ("ctrlKey", "metaKey", "shiftKey", "altKey"):
            self.assertEqual(mesures[touche]["ouvertures"], 0, touche)
            self.assertEqual(mesures[touche]["preventDefault"], 0, touche)
            self.assertFalse(mesures[touche]["defaultValue"], touche)
        self.assertEqual(mesures["clicMilieu"]["ouvertures"], 0)
        self.assertEqual(mesures["clicMilieu"]["preventDefault"], 0)

    def test_raccourci_web_non_intercepte(self):
        mesure = self.payload["raccourciWeb"]
        self.assertEqual(mesure["ouvertures"], 0)
        self.assertEqual(mesure["preventDefault"], 0)

    def test_application_ouverte_par_un_autre_onglet_est_ramenee(self):
        mesure = self.payload["autreOngletRamene"]
        self.assertEqual(mesure["ouvertures"], 0)
        self.assertEqual(mesure["messages"], ["focus"])
        self.assertEqual(mesure["preventDefault"], 1)

    def test_application_absente_chez_l_autre_onglet_est_ouverte(self):
        mesure = self.payload["autreOngletAbsent"]
        self.assertEqual(mesure["ouvertures"], 1)
        self.assertEqual(mesure["messages"], ["focus"])

    def test_sans_ouverture_connue_le_clic_ouvre_immediatement(self):
        mesure = self.payload["sansOuvertureConnue"]
        self.assertEqual(mesure["ouvertures"], 1)
        # Aucune question posee aux autres onglets : rien n'indique qu'elle est
        # ouverte, attendre ne ferait que retarder le clic.
        self.assertEqual(mesure["messages"], 0)

    def test_ouverture_bloquee_rend_la_main_au_lien(self):
        mesure = self.payload["ouvertureBloquee"]
        self.assertEqual(mesure["ouvertures"], 1)
        self.assertEqual(mesure["lienClique"], 1)
        # Le clic simule reste empeche, mais le lien d'origine a ete declenche
        # une seule fois : pas de boucle de reouverture.
        self.assertEqual(mesure["preventDefault"], 1)


if __name__ == "__main__":
    unittest.main()
