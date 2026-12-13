"""Tests de la fenetre de configuration : connexion et exposition.

Deux axes, un seul choix chacun. Le mode d'exposition est enregistre dans
`FABSUITE_EXPOSITION` (`local`, `https-local`, `domaine`). Une installation
anterieure n'a pas cette cle : le mode est deduit de `FABSUITE_DOMAINE`, sans
erreur et sans ecriture.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui
from fabsuite_health import (
    EXPOSITION_KEY,
    EXPOSITION_MODES,
    build_health_report,
    deduce_exposition,
    validate_exposition_setting,
)


class ExpositionLectureTest(unittest.TestCase):
    """Une installation existante se lit sans la nouvelle cle."""

    def test_installation_sans_cle_ni_domaine_est_locale(self):
        rapport = build_health_report(env_text="FABHOME_PORT=3001\n")

        self.assertEqual(rapport["exposition"], "local")
        self.assertFalse(rapport["exposition_explicite"])

    def test_installation_sans_cle_mais_avec_domaine_est_en_mode_domaine(self):
        rapport = build_health_report(env_text="FABSUITE_DOMAINE=mawheart.fr\n")

        self.assertEqual(rapport["exposition"], "domaine")
        self.assertFalse(rapport["exposition_explicite"])
        self.assertEqual(rapport["domaine"], "mawheart.fr")

    def test_la_cle_explicite_gagne_sur_la_deduction(self):
        rapport = build_health_report(
            env_text="FABSUITE_DOMAINE=mawheart.fr\nFABSUITE_EXPOSITION=https-local\n"
        )

        self.assertEqual(rapport["exposition"], "https-local")
        self.assertTrue(rapport["exposition_explicite"])

    def test_une_valeur_inconnue_est_ignoree_a_la_lecture(self):
        mode, explicite = deduce_exposition(
            {"FABSUITE_EXPOSITION": "autre", "FABSUITE_DOMAINE": "mawheart.fr"}
        )

        self.assertEqual(mode, "domaine")
        self.assertFalse(explicite)

    def test_les_trois_valeurs_sont_acceptees(self):
        for mode in EXPOSITION_MODES:
            with self.subTest(mode=mode):
                self.assertEqual(validate_exposition_setting(mode), "")

    def test_une_valeur_inconnue_est_refusee_avec_la_correction(self):
        message = validate_exposition_setting("tls")

        self.assertIn("inconnu", message)
        self.assertIn("Nom de domaine", message)

    def test_la_connexion_reste_lue_dans_fabsuite_oidc_enabled(self):
        rapport = build_health_report(env_text="FABSUITE_OIDC_ENABLED=1\n")
        self.assertTrue(rapport["oidc_enabled"])

        rapport = build_health_report(env_text="FABSUITE_OIDC_ENABLED=0\n")
        self.assertFalse(rapport["oidc_enabled"])


class ExpositionEcritureTest(unittest.TestCase):
    """L'ecriture ne touche ni aux autres lignes ni aux commentaires."""

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend._require_connection = lambda: None
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"

    def _fichier_reel(self, dossier, contenu):
        chemin = Path(dossier) / "fabsuite-ubuntu.env"
        chemin.write_text(contenu, encoding="utf-8")
        self.backend._health_env_path = lambda remote_dir: str(chemin)
        self.backend._read_remote_text = lambda path: Path(path).read_text(
            encoding="utf-8"
        )
        self.backend._write_remote_env = lambda path, texte: Path(path).write_text(
            texte, encoding="utf-8"
        )
        return chemin

    def test_le_mode_est_ecrit_et_les_autres_lignes_sont_gardees(self):
        contenu = (
            "# Configuration FabSuite\n"
            "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
            "\n"
            "# Domaine public garde pour plus tard\n"
            "FABSUITE_DOMAINE='mawheart.fr'\n"
        )
        with tempfile.TemporaryDirectory() as dossier:
            chemin = self._fichier_reel(dossier, contenu)

            resultat = self.backend.health_save_env(
                {EXPOSITION_KEY: "https-local", "FABSUITE_OIDC_ENABLED": "0"}
            )

            self.assertTrue(resultat.get("ok"), resultat)
            ecrit = chemin.read_text(encoding="utf-8")
        self.assertIn("# Configuration FabSuite", ecrit)
        self.assertIn("# Domaine public garde pour plus tard", ecrit)
        self.assertIn("FABSUITE_NOTIFY_EMAIL=ancien@exemple.org", ecrit)
        self.assertIn("FABSUITE_DOMAINE='mawheart.fr'", ecrit)
        self.assertIn("FABSUITE_EXPOSITION='https-local'", ecrit)
        self.assertEqual(resultat["saved"][EXPOSITION_KEY], "https-local")

    def test_un_mode_deja_present_est_remplace_sans_doublon(self):
        contenu = "FABSUITE_EXPOSITION='local'\nAUTRE_VALEUR=gardee\n"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = self._fichier_reel(dossier, contenu)

            resultat = self.backend.health_save_env({EXPOSITION_KEY: "domaine"})

            self.assertTrue(resultat.get("ok"), resultat)
            ecrit = chemin.read_text(encoding="utf-8")
        self.assertEqual(ecrit.count("FABSUITE_EXPOSITION="), 1)
        self.assertIn("FABSUITE_EXPOSITION='domaine'", ecrit)

    def test_un_mode_inconnu_est_refuse_sans_ecriture(self):
        contenu = "AUTRE_VALEUR=gardee\n"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = self._fichier_reel(dossier, contenu)

            resultat = self.backend.health_save_env({EXPOSITION_KEY: "tls"})

            ecrit = chemin.read_text(encoding="utf-8")
        self.assertIn("error", resultat)
        self.assertEqual(ecrit, contenu)


NODE = shutil.which("node")
DRIVER = ROOT / "tests" / "js" / "config_modes_check.js"


@unittest.skipUnless(NODE, "node introuvable : rendu JS de la configuration ignore")
class ConfigModesRenduTest(unittest.TestCase):
    """La fenetre reelle affiche les bons champs et ne perd aucune valeur."""

    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s" % (proc.returncode, proc.stderr)
            )
        cls.scenarios = json.loads(proc.stdout)["scenarios"]

    def test_quatre_boutons_un_seul_actif(self):
        fenetre = self.scenarios["domaine_compte_local"]

        self.assertEqual(fenetre["boutons"], 4)
        self.assertEqual(fenetre["actifs"], ["domaine"])

    def test_le_champ_domaine_n_apparait_qu_en_mode_domaine(self):
        fenetre = self.scenarios["bascule_exposition"]

        self.assertFalse(fenetre["retour_domaine"]["domaineMasque"])
        self.assertTrue(fenetre["local"]["domaineMasque"])
        self.assertTrue(fenetre["https_local"]["domaineMasque"])

    def test_un_changement_de_mode_ne_perd_aucune_valeur(self):
        fenetre = self.scenarios["bascule_exposition"]

        self.assertEqual(fenetre["local"]["domaine"], "mawheart.fr")
        self.assertEqual(fenetre["https_local"]["domaine"], "mawheart.fr")
        self.assertEqual(fenetre["retour_domaine"]["domaine"], "mawheart.fr")

    def test_compte_local_masque_les_champs_oidc_sans_les_effacer(self):
        fenetre = self.scenarios["bascule_connexion"]

        self.assertFalse(fenetre["sso"]["oidcMasque"])
        self.assertTrue(fenetre["local"]["oidcMasque"])
        self.assertEqual(
            fenetre["retour"]["emitter"], "https://auth.exemple.org/realms/fablab"
        )

    def test_la_cle_n_est_pas_ecrite_sans_choix_explicite(self):
        fenetre = self.scenarios["installation_sans_cle"]

        # Installation existante : le domaine renseigne vaut le mode domaine.
        self.assertEqual(fenetre["ouverture"]["actifs"], ["domaine"])
        self.assertFalse(fenetre["cleEnvoyee"])
        self.assertEqual(fenetre["oidc"], "0")

    def test_un_mode_clique_est_ecrit(self):
        fenetre = self.scenarios["mode_choisi"]

        self.assertEqual(fenetre["exposition"], "https-local")
        self.assertEqual(fenetre["oidc"], "1")

    def test_le_bouton_domaine_ouvre_la_fenetre_sur_le_mode_domaine(self):
        fenetre = self.scenarios["bouton_domaine"]

        self.assertEqual(fenetre["actifs"], ["domaine"])
        self.assertFalse(fenetre["domaineMasque"])


if __name__ == "__main__":
    unittest.main()
