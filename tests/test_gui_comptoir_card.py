"""Carte « Postes de comptoir » du centre de contrôle (GUI Eel).

Trois familles de contrôles, sans navigateur :

- le balisage garde la carte dans l'interface avancée seulement ;
- le texte dit ce qu'est un poste et que la personne déclarée n'est pas
  prouvée ;
- le backend appelle réellement `comptoir_admin.py` en mode Local, sur un
  registre temporaire (aucun SSH, aucun réseau).
"""

import importlib.util
import html as html_module
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"


def _charger_gui():
    nom = "_gui_postes_comptoir"
    if nom in sys.modules:
        return sys.modules[nom]
    spec = importlib.util.spec_from_file_location(nom, ROOT / "fabsuite_ssh_gui.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


class MarkupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.texte = html_module.unescape(cls.html)
        cls.js = JS.read_text(encoding="utf-8")

    def test_carte_dans_l_interface_avancee_seulement(self):
        debut_simple = self.html.index('id="simpleShell"')
        debut_avance = self.html.index('id="appShell"')
        position = self.html.index('id="posteCard"')
        self.assertLess(debut_simple, debut_avance)
        self.assertGreater(position, debut_avance)
        self.assertNotIn('id="posteCard"', self.html[debut_simple:debut_avance])

    def test_explication_et_honnetete(self):
        self.assertIn("Un poste de comptoir est un ordinateur partagé", self.texte)
        self.assertIn(
            "La personne déclarée sur un poste n'est pas prouvée", self.texte
        )
        # Les deux applications concernées sont nommées.
        self.assertIn("FabTrack", self.texte)
        self.assertIn("PretGo", self.texte)

    def test_champs_et_boutons(self):
        for identifiant in ("posteNom", "posteAdd", "posteRefresh", "posteRows", "posteError"):
            with self.subTest(identifiant=identifiant):
                self.assertIn(f'id="{identifiant}"', self.html)
        self.assertIn("Enregistrer le poste", self.texte)
        self.assertIn("Révoquer", self.js)

    def test_javascript_appelle_les_trois_fonctions(self):
        for fonction in ("eel.postes_list", "eel.poste_add", "eel.poste_revoke"):
            with self.subTest(fonction=fonction):
                self.assertIn(fonction, self.js)
        self.assertIn("refreshPostes", self.js)


class BackendLocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.registre = Path(cls._tmp.name) / "comptoir"
        cls._ancien = os.environ.get("FABSUITE_COMPTOIR_DIR")
        os.environ["FABSUITE_COMPTOIR_DIR"] = str(cls.registre)
        cls.gui = _charger_gui()
        # Eel refuse d'exposer deux fois le meme nom : un seul backend pour
        # toute la classe, comme dans l'application reelle.
        cls.backend = cls.gui.FabSuiteBackend()
        cls.backend.state["run_mode"] = "local"

    @classmethod
    def tearDownClass(cls):
        if cls._ancien is None:
            os.environ.pop("FABSUITE_COMPTOIR_DIR", None)
        else:
            os.environ["FABSUITE_COMPTOIR_DIR"] = cls._ancien
        cls._tmp.cleanup()

    def setUp(self):
        for fichier in self.registre.glob("postes.json"):
            fichier.unlink()

    def test_liste_vide(self):
        reponse = self.backend.postes_list()
        self.assertTrue(reponse.get("ok"), reponse)
        self.assertEqual(reponse.get("postes"), [])

    def test_ajout_puis_liste_avec_liens(self):
        reponse = self.backend.poste_add("Comptoir prêts")
        self.assertTrue(reponse.get("ok"), reponse)
        poste = reponse["poste"]
        self.assertTrue(poste["id"].startswith("p-"))

        liste = self.backend.postes_list()
        self.assertTrue(liste.get("ok"), liste)
        self.assertEqual(len(liste["postes"]), 1)
        poste = liste["postes"][0]
        self.assertEqual(poste["nom"], "Comptoir prêts")
        self.assertEqual(poste["revoque_le"], "")
        applications = {lien["app"]: lien["url"] for lien in poste["liens"]}
        self.assertEqual(set(applications), {"FabTrack", "PretGo"})
        self.assertIn("/fabsuite/poste/activer?poste=", applications["FabTrack"])
        self.assertIn("code=", applications["PretGo"])
        self.assertIn(":5555", applications["FabTrack"])
        self.assertIn(":5000", applications["PretGo"])

    def test_revocation_retire_les_liens(self):
        poste = self.backend.poste_add("Comptoir atelier")["poste"]
        reponse = self.backend.poste_revoke(poste["id"])
        self.assertTrue(reponse.get("ok"), reponse)

        liste = self.backend.postes_list()
        self.assertTrue(liste["postes"][0]["revoque_le"])
        self.assertEqual(liste["postes"][0]["liens"], [])

    def test_nom_vide_refuse(self):
        reponse = self.backend.poste_add("   ")
        self.assertFalse(reponse.get("ok"))
        self.assertIn("nom", reponse.get("error", "").lower())

    def test_identifiant_inconnu_refuse(self):
        reponse = self.backend.poste_revoke("p-inconnu")
        self.assertFalse(reponse.get("ok"))
        self.assertIn("inconnu", reponse.get("error", "").lower())

    def test_env_du_domaine_public(self):
        valeurs = self.gui.FabSuiteBackend._poste_env(
            "FABSUITE_DOMAINE=lycee.example\nFABTRACK_PORT=5555\n"
        )
        self.assertEqual(valeurs["FABSUITE_DOMAINE"], "lycee.example")
        self.assertEqual(valeurs["FABTRACK_PORT"], "5555")


if __name__ == "__main__":
    unittest.main()
