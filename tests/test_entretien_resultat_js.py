"""Carte Entretien (DOM JS simulé) : le resultat d'une action reste affiche.

Le pilote `tests/js/entretien_resultat_check.js` execute `refreshEntretien`,
`entretienLancer` et `entretienEnregistrer` de `web/js/app.js` dans Node. Le
rafraichissement d'etat qui suit une action ne doit jamais ecraser son resultat
avec le rappel « Le passage automatique n'est pas encore installe ».
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "web" / "js" / "app.js"
DRIVER = ROOT / "tests" / "js" / "entretien_resultat_check.js"
NODE = shutil.which("node")

RAPPEL = "Le passage automatique n'est pas encore installé."


@unittest.skipUnless(NODE, "node introuvable : test JS ignoré")
class EntretienResultatJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(APP)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def scenario(self, nom):
        self.assertIn(nom, self.mesures)
        return self.mesures[nom]

    def test_rappel_affiche_a_l_ouverture_si_timer_absent(self):
        mesures = self.scenario("avantAnalyse")

        self.assertIn(RAPPEL, mesures["texte"])
        self.assertIn("Clique sur « Enregistrer »", mesures["texte"])
        self.assertEqual(mesures["badge"], "NON INSTALLÉ")

    def test_resultat_de_l_analyse_reste_affiche(self):
        mesures = self.scenario("apresAnalyse")

        self.assertIn("Sauvegardes : 8 valide(s)", mesures["texte"])
        self.assertIn("Aucun octet supprimé", mesures["texte"])
        self.assertNotIn(RAPPEL, mesures["texte"])
        # Le badge continue de dire la verite sur le timer.
        self.assertEqual(mesures["badge"], "NON INSTALLÉ")

    def test_message_d_enregistrement_reste_affiche(self):
        mesures = self.scenario("apresEnregistrement")

        self.assertIn("Réglages enregistrés", mesures["texte"])
        self.assertNotIn(RAPPEL, mesures["texte"])

    def test_echec_de_l_analyse_reste_affiche(self):
        mesures = self.scenario("apresEchec")

        self.assertIn("Le helper ne repond pas.", mesures["texte"])
        self.assertNotIn(RAPPEL, mesures["texte"])

    def test_retour_en_mode_local_dit_ssh_requis(self):
        mesures = self.scenario("retourLocal")

        self.assertEqual(mesures["badge"], "SSH REQUIS")


if __name__ == "__main__":
    unittest.main()
