"""Installation des dependances du GUI SSH (Eel, paramiko).

Defaut du premier lancement sur un PC neuf : pip installait dans le dossier
user-site, l'import en cours de processus ne voyait pas le paquet et le GUI
s'arretait avec un message generique. Pip n'a pas echoue : il faut capter sa
sortie, replier sur `--user` en cas d'echec de droits, rafraichir le cache
d'import et confirmer dans un sous-processus avant de conclure a l'echec.

Aucun acces reseau : pip et le sous-processus de verification sont simules.
"""

import contextlib
import io
import site
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

# Stubs avant import du GUI, comme les autres tests racine.
if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui as gui

ROOT = Path(__file__).resolve().parent.parent


def resultat(code, sortie=""):
    return subprocess.CompletedProcess([], code, stdout=sortie, stderr=None)


class EnsurePackageTests(unittest.TestCase):
    def test_pip_reussit_et_import_differe(self):
        module = types.ModuleType("eel_test")
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append((commande, kwargs))
            return resultat(0, "Successfully installed eel")

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=[ImportError("absent"), module]
        ) as import_module, mock.patch.object(
            gui.importlib, "invalidate_caches"
        ) as invalider, mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            obtenu = gui._ensure_package("eel")

        self.assertIs(obtenu, module)
        self.assertEqual(
            commandes[0][0], [sys.executable, "-m", "pip", "install", "eel"]
        )
        self.assertNotIn("--user", commandes[0][0])
        self.assertNotIn("DEVNULL", repr(commandes[0][1].get("stdout")))
        self.assertEqual(commandes[0][1]["stdout"], subprocess.PIPE)
        self.assertEqual(commandes[0][1]["stderr"], subprocess.STDOUT)
        # La capture se fait en octets : pas de décodage strict dans le thread.
        self.assertNotIn("text", commandes[0][1])
        self.assertNotIn("encoding", commandes[0][1])
        self.assertGreaterEqual(import_module.call_count, 2)
        invalider.assert_called()

    def test_import_confirme_dans_un_sous_processus_avant_reussite(self):
        module = types.ModuleType("eel_test")
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            if commande[1:3] == ["-m", "pip"]:
                return resultat(0, "Successfully installed eel")
            return resultat(0, "")

        with mock.patch.object(
            gui.importlib,
            "import_module",
            side_effect=[
                ImportError("absent"),
                ImportError("cache"),
                ImportError("site"),
                module,
            ],
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            obtenu = gui._ensure_package("eel")

        self.assertIs(obtenu, module)
        self.assertEqual(
            commandes[1], [sys.executable, "-c", "import eel"]
        )

    def test_pip_echoue_remonte_le_code_et_la_sortie(self):
        sortie_pip = "ERROR: Could not find a version that satisfies the requirement eel"
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            return resultat(1, sortie_pip)

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=ImportError("absent")
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            with self.assertRaises(RuntimeError) as contexte:
                gui._ensure_package("eel")

        message = str(contexte.exception)
        self.assertIn("pip code 1", message)
        self.assertIn(sortie_pip, message)
        self.assertEqual(len(commandes), 1)
        self.assertNotIn("--user", commandes[0])
        self.assertNotIn("sudo", commandes[0])
        self.assertNotIn("--break-system-packages", commandes[0])

    def test_echec_de_droits_repli_user(self):
        module = types.ModuleType("eel_test")
        commandes = []
        sorties = [
            resultat(
                1,
                "ERROR: Could not install packages due to an OSError: "
                "[WinError 5] Access is denied. Consider using the --user option.",
            ),
            resultat(0, "Successfully installed eel"),
        ]

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            return sorties[len(commandes) - 1]

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=[ImportError("absent"), module]
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            obtenu = gui._ensure_package("eel")

        self.assertIs(obtenu, module)
        self.assertEqual(len(commandes), 2)
        self.assertEqual(
            commandes[0], [sys.executable, "-m", "pip", "install", "eel"]
        )
        self.assertEqual(
            commandes[1], [sys.executable, "-m", "pip", "install", "--user", "eel"]
        )
        for commande in commandes:
            self.assertNotIn("sudo", commande)
            self.assertNotIn("--break-system-packages", commande)

    def test_echec_de_droits_repli_user_qui_echoue_aussi(self):
        sorties = [
            resultat(1, "ERROR: [Errno 13] Permission denied"),
            resultat(2, "ERROR: Could not install packages: permission denied"),
        ]
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            return sorties[len(commandes) - 1]

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=ImportError("absent")
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            with self.assertRaises(RuntimeError) as contexte:
                gui._ensure_package("eel")

        message = str(contexte.exception)
        self.assertIn("pip code 2", message)
        self.assertIn("permission denied", message)
        self.assertEqual(len(commandes), 2)
        self.assertIn("--user", commandes[1])

    def test_erreur_reseau_ne_declenche_pas_le_repli_user(self):
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            return resultat(1, "ERROR: Could not find a version (network unreachable)")

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=ImportError("absent")
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            with self.assertRaises(RuntimeError):
                gui._ensure_package("eel")

        self.assertEqual(len(commandes), 1)
        self.assertNotIn("--user", commandes[0])

    def test_import_impossible_apres_pip_echoue_avec_verification(self):
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            if commande[1:3] == ["-m", "pip"]:
                return resultat(0, "Successfully installed eel")
            return resultat(1, "ModuleNotFoundError: No module named 'eel'")

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=ImportError("absent")
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            with self.assertRaises(RuntimeError) as contexte:
                gui._ensure_package("eel")

        message = str(contexte.exception)
        self.assertIn("ne peut pas l'importer", message)
        self.assertIn("ModuleNotFoundError", message)
        self.assertEqual(commandes[1], [sys.executable, "-c", "import eel"])

    def test_premier_lancement_avec_vrai_module_dans_user_site(self):
        nom = "fabsuite_faux_paquet_test"
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(lambda: sys.modules.pop(nom, None))
            self.addCleanup(lambda: sys.path.remove(tmp) if tmp in sys.path else None)
            sys.modules.pop(nom, None)
            self.assertNotIn(tmp, sys.path)

            def faux_run(commande, **kwargs):
                if commande[1:3] == ["-m", "pip"]:
                    (Path(tmp) / (nom + ".py")).write_text(
                        "VALEUR = 42\n", encoding="utf-8"
                    )
                    return resultat(0, "Successfully installed " + nom)
                return resultat(0, "")

            with mock.patch.object(
                site, "getusersitepackages", return_value=tmp
            ), mock.patch.object(gui.subprocess, "run", side_effect=faux_run):
                module = gui._ensure_package(nom)

            self.assertEqual(module.VALEUR, 42)
            self.assertIn(tmp, sys.path)

    def test_pip_introuvable_remonte_une_erreur_claire(self):
        with mock.patch.object(
            gui.importlib, "import_module", side_effect=ImportError("absent")
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=OSError("introuvable")
        ):
            with self.assertRaises(RuntimeError) as contexte:
                gui._ensure_package("eel")
        message = str(contexte.exception)
        self.assertIn("pip code 1", message)
        self.assertIn("commande non executable", message)

    def test_paramiko_passe_par_la_meme_fonction(self):
        module = types.ModuleType("paramiko_test")
        commandes = []

        def faux_run(commande, **kwargs):
            commandes.append(commande)
            return resultat(0, "Successfully installed paramiko")

        with mock.patch.object(
            gui.importlib, "import_module", side_effect=[ImportError("absent"), module]
        ), mock.patch.object(
            gui.importlib, "invalidate_caches"
        ), mock.patch.object(
            gui.subprocess, "run", side_effect=faux_run
        ):
            obtenu = gui._ensure_package("paramiko")

        self.assertIs(obtenu, module)
        self.assertEqual(
            commandes[0], [sys.executable, "-m", "pip", "install", "paramiko"]
        )

    def test_pas_de_logique_pip_dupliquee_dans_le_gui(self):
        source = (ROOT / "fabsuite_ssh_gui.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("def _ensure_package("), 1)
        self.assertEqual(source.count('"-m", "pip", "install"'), 1)
        self.assertEqual(source.count("subprocess.DEVNULL"), 0)
        self.assertIn('_ensure_package("paramiko")', source)
        self.assertIn('_ensure_package("eel")', source)


class MessageErreurTests(unittest.TestCase):
    def test_main_eel_absent_remonte_le_message_pip_et_une_consigne(self):
        erreur = (
            "L'installation de eel a echoue (pip code 1). "
            "Sortie de pip :\nERROR: reseau indisponible"
        )
        sortie = io.StringIO()
        with mock.patch.object(gui, "eel", None), mock.patch.dict(
            gui._ERREURS_PAQUETS, {"eel": erreur}, clear=False
        ), contextlib.redirect_stdout(sortie):
            with self.assertRaises(SystemExit) as contexte:
                gui.main()

        self.assertEqual(contexte.exception.code, 1)
        texte = sortie.getvalue()
        self.assertIn("ERROR: reseau indisponible", texte)
        self.assertIn("pip code 1", texte)
        self.assertIn("Internet", texte)
        self.assertIn("raccourci", texte)
        self.assertNotIn("Eel is required. Run: pip install eel", texte)

    def test_message_paramiko_absent_remonte_le_detail(self):
        with mock.patch.dict(
            gui._ERREURS_PAQUETS,
            {"paramiko": "L'installation de paramiko a echoue (pip code 1)."},
            clear=False,
        ):
            message = gui.message_paquet_absent(
                "paramiko",
                "le composant SSH paramiko",
                "La connexion SSH ne peut pas demarrer",
            )
        self.assertIn("La connexion SSH ne peut pas demarrer", message)
        self.assertIn("pip code 1", message)
        self.assertIn("Internet", message)

    def test_detection_echec_droits(self):
        self.assertTrue(gui._est_echec_droits(1, "Access is denied"))
        self.assertTrue(gui._est_echec_droits(1, "Consider using the --user option"))
        self.assertFalse(gui._est_echec_droits(0, "Access is denied"))
        self.assertFalse(gui._est_echec_droits(1, "network unreachable"))

    def test_resume_sortie_tronque_par_la_fin(self):
        texte = "x" * 50 + "FIN"
        resume = gui._resume_sortie(texte, limite=10)
        self.assertTrue(resume.startswith("..."))
        self.assertTrue(resume.endswith("FIN"))
        self.assertEqual(gui._resume_sortie("  court  "), "court")


if __name__ == "__main__":
    unittest.main()
