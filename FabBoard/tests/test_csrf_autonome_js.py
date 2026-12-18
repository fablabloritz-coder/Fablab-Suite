"""Tests navigateur (sous Node) du script CSRF autonome de fabsuite_core.

Le script commun est execute avec un DOM et un fetch simules : reprise apres
un 403 « Jeton CSRF manquant ou invalide », jeton frais partage entre requetes
paralleles, un seul rejeu (pas de boucle), aucun rejeu pour un autre 403 ou
401, et renouvellement du jeton avant l'envoi des formulaires de connexion.
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
DRIVER = Path(__file__).resolve().parent / "js" / "csrf_autonome_check.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node introuvable : test JS du jeton CSRF ignore")
class CsrfAutonomeJsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = dict(os.environ)
        env["TZ"] = env.get("TZ", "Europe/Paris")
        proc = subprocess.run(
            [NODE, str(DRIVER)],
            cwd=str(APP),
            capture_output=True,
            encoding="utf-8",
            timeout=120,
            env=env,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.resultats = json.loads(proc.stdout)

    def test_403_csrf_demande_un_jeton_frais_et_rejoue(self):
        reprise = self.resultats["reprise"]
        self.assertEqual(reprise["statut"], 200)
        self.assertEqual(reprise["corps"], {"success": True})
        self.assertEqual(reprise["meta"], "frais")
        self.assertEqual(
            [(a["methode"], a["tok"]) for a in reprise["appels"]],
            [
                ("POST", "ancien"),
                ("GET", None),
                ("POST", "frais"),
            ],
        )
        self.assertEqual(reprise["appels"][1]["url"], "/admin/csrf-token")

    def test_requete_suivante_utilise_le_jeton_frais(self):
        reprise = self.resultats["reprise"]
        self.assertEqual(reprise["suivante"], {"statut": 200, "tok": "frais"})

    def test_requetes_paralleles_partagent_une_seule_demande_de_jeton(self):
        concurrent = self.resultats["concurrent"]
        self.assertEqual(concurrent["statuts"], [200, 200, 200])
        self.assertEqual(concurrent["requetesJeton"], 1)
        self.assertEqual(concurrent["reprisesFrais"], 3)

    def test_pas_de_boucle_infinie_si_le_jeton_frais_est_refuse(self):
        boucle = self.resultats["boucle"]
        self.assertEqual(boucle["statut"], 403)
        self.assertEqual(boucle["appels"], 3)

    def test_autre_403_et_401_non_rejoues(self):
        autres = self.resultats["autres"]
        self.assertEqual(autres["statutVerrou"], 403)
        self.assertEqual(autres["hrefVerrou"], "/admin/unlock")
        self.assertEqual(autres["statutAuth"], 401)
        self.assertEqual(autres["requetesJeton"], 0)
        self.assertEqual(autres["appels"], 2)

    def test_corps_non_rejouable_na_pas_de_rejeu(self):
        corps = self.resultats["corpsNonRejouable"]
        self.assertEqual(corps, {"statut": 403, "appels": 1})

    def test_double_clic_sur_le_formulaire_ne_soumet_qu_une_fois(self):
        double = self.resultats["formulaireDouble"]
        self.assertEqual(
            double, {"soumis": 1, "valeur": "frais", "requetes": 1}
        )

    def test_formulaire_envoie_avec_un_jeton_frais(self):
        formulaire = self.resultats["formulaire"]
        self.assertEqual(
            formulaire["ok"],
            {
                "prevented": True,
                "valeur": "frais",
                "soumis": True,
                "memeFormulaire": True,
                "appels": ["/admin/csrf-token"],
            },
        )
        self.assertEqual(
            formulaire["echec"],
            {"prevented": True, "valeur": "ancien", "soumis": True},
        )


if __name__ == "__main__":
    unittest.main()
