"""Parcours complet d'un utilisateur qui ne connait pas FabLab Suite.

Le test suit l'ordre du document `docs/utilisateur-naif.md` :

1. page de telechargement et documentation ;
2. commande unique et premier ecran ;
3. connexion par mot de passe, cle SSH, raccourci bureau ;
4. installation annoncee, puis choix du chiffrement ;
5. premier compte administrateur ;
6. cinq adresses ouvertes ;
7. erreurs provoquees : mauvais mot de passe, nom vide, port occupe,
   double action, retour arriere, deuxieme onglet ;
8. retour un mois plus tard, sans reinstallation.

Le DOM et Eel sont simules par `tests/js/naive_journey_check.js`. Aucun
serveur Ubuntu, aucun navigateur et aucune connexion SSH reelle ne sont
utilises : le document dit ce qui reste a essayer sur une vraie machine.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from flask import Flask

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui  # noqa: E402

HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
README = ROOT / "README.md"
DRIVER = ROOT / "tests" / "js" / "naive_journey_check.js"
NODE = shutil.which("node")
AUTH_PATH = ROOT / "FabHome" / "fabsuite_core" / "auth.py"


def _charger_auth():
    spec = importlib.util.spec_from_file_location("fabsuite_auth_naif", AUTH_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DocumentationDebutantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")

    def test_readme_commence_par_les_quatre_gestes(self):
        debut = self.readme[: self.readme.index("## Les cinq applications")]
        self.assertIn("Vous découvrez FabLab Suite", debut)
        self.assertIn("Ubuntu", debut)
        self.assertIn("PowerShell", debut)
        self.assertIn("run_fabsuite_ssh.ps1", debut)
        self.assertIn("Je n'en ai pas encore", debut)
        self.assertIn("docs/utilisateur-naif.md", debut)

    def test_guide_ubuntu_sans_connaissance_linux(self):
        bloc = self.html[self.html.index('id="firstRunTutorial"') :]
        bloc = bloc[: bloc.index('id="firstRunSuccess"')]
        texte = " ".join(bloc.split())
        for attendu in (
            "ubuntu.com/download/desktop",
            "Ctrl + Alt + T",
            "sudo apt update",
            "openssh-server",
            "systemctl status ssh",
            "hostname -I",
            "adresse fixe",
            "responsable du réseau",
            "Ce que tu dois voir",
            "Où vérifier",
        ):
            self.assertIn(attendu, texte)
        self.assertNotIn("reverse proxy", texte.lower())

    def test_le_conseil_de_chiffrement_est_visible(self):
        self.assertIn('id="simpleSetupTip"', self.html)
        self.assertIn("Chiffré (HTTPS local)", self.html)
        self.assertIn("simple-choice-recommended", self.html)
        self.assertIn("fabriquer", self.html)
        self.assertIn(
            ".simple-setup-tip",
            (ROOT / "web" / "css" / "app.css").read_text(encoding="utf-8"),
        )


@unittest.skipUnless(NODE, "node introuvable : parcours naif ignore")
class ParcoursJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(JS)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )
        if proc.returncode != 0:
            raise AssertionError(proc.stderr or proc.stdout)
        cls.scenarios = json.loads(proc.stdout)["scenarios"]

    def test_1_premier_ecran_deux_choix_et_rien_d_autre(self):
        accueil = self.scenarios["accueil"]
        self.assertTrue(accueil["visible"])
        self.assertTrue(accueil["choixVisible"])
        self.assertFalse(accueil["connexionVisible"])
        self.assertFalse(accueil["tutorielVisible"])

    def test_2_guide_lisible_puis_adresse_reprise(self):
        tutoriel = self.scenarios["tutoriel"]
        self.assertTrue(tutoriel["visible"])
        self.assertTrue(tutoriel["ubuntuLien"])
        self.assertTrue(tutoriel["terminal"])
        self.assertTrue(tutoriel["ssh"])
        connexion = self.scenarios["connexion"]
        self.assertTrue(connexion["visible"])
        self.assertEqual(connexion["host"], "192.168.1.50")
        self.assertTrue(connexion["boutonActif"])

    def test_3_mauvais_mot_de_passe_phrase_claire(self):
        erreur = self.scenarios["mauvaisMotDePasse"]
        self.assertTrue(erreur["visible"])
        self.assertIn("refusé", erreur["texte"])
        self.assertIn("Vérifie l'identifiant", erreur["action"])
        self.assertFalse(erreur["technique"])

    def test_4_connexion_reussie_et_cle_ssh(self):
        succes = self.scenarios["connexionReussie"]
        self.assertTrue(succes["successVisible"])
        self.assertIn("prochaine fois", succes["keyMessage"])
        self.assertTrue(self.scenarios["entree"]["premierEcranCache"])
        self.assertTrue(self.scenarios["entree"]["modeSimple"])

    def test_5_installation_annoncee_et_prochaine_etape(self):
        choix = self.scenarios["choix"]
        self.assertEqual(choix["httpsCoche"], True)
        self.assertTrue(choix["actif"])
        installation = self.scenarios["installation"]
        self.assertIn("Préparation", installation["etapes"][0])
        self.assertGreaterEqual(len(installation["etapes"]), 2)
        self.assertIn("C'est prêt", installation["resultat"])
        self.assertTrue(installation["prochaineEtapeAdmin"])
        self.assertIn("simple_install_update", installation["appels"])

    def test_6_cinq_adresses_et_ouverture(self):
        adresses = self.scenarios["adresses"]["lignes"]
        self.assertEqual(len(adresses), 5)
        self.assertEqual(
            [ligne["nom"] for ligne in adresses],
            ["FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory"],
        )
        self.assertEqual(self.scenarios["ouverture"]["demandees"], self.scenarios["ouverture"]["appels"])

    def test_7_nom_vide_refuse_sans_appel_reseau(self):
        vide = self.scenarios["nomVide"]
        self.assertIn("Il manque une information", vide["texte"])
        self.assertIn("Remplis les deux champs", vide["texte"])
        self.assertFalse(vide["appelReseau"])

    def test_7_port_occupe_phrase_claire(self):
        port = self.scenarios["portOccupe"]
        self.assertIn("port", port["texte"].lower())
        self.assertIn("Ferme l'autre programme", port["texte"])
        self.assertFalse(port["technique"])

    def test_7_retour_arriere_garde_le_choix(self):
        self.assertTrue(self.scenarios["retour"]["choixVisible"])

    def test_8_un_mois_plus_tard_tout_est_la(self):
        retour = self.scenarios["retourUnMois"]
        self.assertEqual(retour["bouton"], "Tout est à jour")
        self.assertFalse(retour["actif"])
        self.assertEqual(retour["adresses"], 5)
        self.assertTrue(retour["premiereAdresse"].startswith("https://"))


class ErreursBackendTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend.__new__(
            fabsuite_ssh_gui.FabSuiteBackend
        )
        self.backend._action_running = False

    def test_mauvais_mot_de_passe(self):
        class AuthenticationException(Exception):
            pass

        ancien = getattr(fabsuite_ssh_gui.paramiko, "AuthenticationException", None)
        fabsuite_ssh_gui.paramiko.AuthenticationException = AuthenticationException
        try:
            resultat = fabsuite_ssh_gui.FabSuiteBackend._classer_echec_connexion(
                AuthenticationException("Authentication failed"), "192.168.1.50", "fablab", 22
            )
        finally:
            if ancien is None:
                del fabsuite_ssh_gui.paramiko.AuthenticationException
            else:
                fabsuite_ssh_gui.paramiko.AuthenticationException = ancien
        self.assertEqual(resultat["code"], "identifiants")
        self.assertIn("refusé", resultat["titre"])
        self.assertNotIn("Traceback", resultat["message"])
        self.assertNotIn("Exception", resultat["message"])

    def test_nom_vide(self):
        resultat = self.backend.test_ssh_connection("", "", 22, "password", "x", "")
        self.assertEqual(resultat["code"], "saisie")
        self.assertIn("Il manque une information", resultat["titre"])
        self.assertIn("Remplis les deux champs", resultat["action"])
        self.assertNotIn("Traceback", str(resultat))

    def test_port_occupe(self):
        titre, action = fabsuite_ssh_gui.FabSuiteBackend._simple_failure(
            Exception("Bind for 0.0.0.0:3443 failed: port is already allocated")
        )
        self.assertIn("port", titre.lower())
        self.assertIn("Ferme l'autre programme", action)
        self.assertNotIn("Traceback", titre + action)

    def test_double_clic_refuse_la_deuxieme_action(self):
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.backend._read_remote_text = lambda _chemin: ""
        self.backend._action_running = True
        resultat = self.backend.simple_install_update("local", "local")
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["titre"], "Action en cours")
        self.assertIn("Attends la fin", resultat["action"])

    def test_choix_incomplet_dit_les_quatre_options(self):
        resultat = self.backend.simple_install_update("", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("quatre options", resultat["action"])

    def test_cinq_adresses_https(self):
        self.backend.state = {"host": "192.168.1.50"}
        adresses = self.backend.simple_addresses({}, "https-local")
        self.assertEqual(len(adresses), 5)
        self.assertEqual(
            [adresse["url"] for adresse in adresses],
            [
                "https://192.168.1.50:3443",
                "https://192.168.1.50:3444",
                "https://192.168.1.50:3445",
                "https://192.168.1.50:3446",
                "https://192.168.1.50:3447",
            ],
        )


class PremierCompteAdminTest(unittest.TestCase):
    TEST_PASSWORD = "Test-Local-2026!"

    def setUp(self):
        self.auth = _charger_auth()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Flask("naif-admin")
        self.app.secret_key = "secret-naif-test-0123456789abcdef"
        self.app.config["TESTING"] = True
        self.auth.init_admin_auth(
            self.app,
            data_dir=self.tmp.name,
            app_name="naif",
            brand="FabLab Suite",
        )
        ok, message = self.auth.AdminAuth(self.tmp.name).reset_password(
            self.TEST_PASSWORD
        )
        self.assertTrue(ok, message)

    def test_les_champs_disent_ce_qu_ils_attendent(self):
        client = self.app.test_client()
        page = client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        texte = page.get_data(as_text=True)
        self.assertIn("Keycloak non configuré", texte)
        self.assertIn("Identifiant", texte)
        self.assertIn("Mot de passe", texte)
        self.assertNotIn("Première connexion", texte)

        login = client.post(
            "/admin/login",
            data={"username": "admin", "password": self.TEST_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)
        page = client.get("/admin/password")
        texte = page.get_data(as_text=True)
        self.assertIn("Mot de passe actuel", texte)
        self.assertIn("Nouveau mot de passe", texte)
        self.assertIn("Confirmer le nouveau mot de passe", texte)
        self.assertNotIn("1234", texte)
        self.assertIn("une phrase facile à retenir", texte)
        self.assertIn("Tapez le même mot de passe une seconde fois", texte)

    def test_mot_de_passe_trop_simple_refuse_avec_une_phrase(self):
        store = self.auth.AdminAuth(self.tmp.name)
        for faible in ("123456", "azerty", "motdepasse", "password"):
            with self.subTest(faible=faible):
                ok, message = store.change_password(self.TEST_PASSWORD, faible)
                self.assertFalse(ok)
                self.assertIn("trop simple", message)
                self.assertNotIn("regex", message.lower())
                self.assertNotIn("caractère spécial", message.lower())

    def test_mot_de_passe_vide_ou_court_refuse(self):
        store = self.auth.AdminAuth(self.tmp.name)
        ok, message = store.change_password(self.TEST_PASSWORD, "")
        self.assertFalse(ok)
        self.assertIn("au moins", message)
        ok, message = store.change_password(self.TEST_PASSWORD, "abc")
        self.assertFalse(ok)
        self.assertIn("au moins", message)

    def test_mot_de_passe_correct_accepte(self):
        store = self.auth.AdminAuth(self.tmp.name)
        ok, message = store.change_password(
            self.TEST_PASSWORD, "trois mots solides"
        )
        self.assertTrue(ok, message)
        self.assertTrue(store.verify("admin", "trois mots solides"))


if __name__ == "__main__":
    unittest.main()
