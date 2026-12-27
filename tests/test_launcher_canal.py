"""Tests du raccourci Bureau et du canal du lanceur (interface 2.59).

Le raccourci cree par le GUI doit lancer le helper du canal installe : la
branche `beta` quand la beta est installee, `main` sinon. Il detecte aussi un
raccourci qui pointe vers un autre dossier, un ancien script local ou le
mauvais canal, et propose une reparation en un clic.
"""

import base64
import hashlib
import json
import os
import stat
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import fabsuite_modes
import fabsuite_ssh_gui

HOME = str(Path.home())


def props_lanceur(url, branche="", dossier=HOME, cible="powershell.exe", update=True):
    arguments = (
        '-NoProfile -ExecutionPolicy Bypass -Command "& '
        f"([scriptblock]::Create((Invoke-RestMethod '{url}')))"
    )
    if branche:
        arguments += f" -Branch {branche}"
    if update:
        arguments += " -Update"
    arguments += '"'
    return {
        "TargetPath": cible,
        "Arguments": arguments,
        "WorkingDirectory": dossier,
    }


def ecrire_cache(dossier, canal, version="2.59", contenu=None, empreinte=None):
    base = Path(dossier)
    (base / "web" / "js").mkdir(parents=True, exist_ok=True)
    texte = contenu if contenu is not None else f"interface v{version}"
    index = base / "web" / "index.html"
    index.write_text(texte, encoding="utf-8")
    for rel in (
        "fabsuite_ssh_gui.py",
        "fabsuite-ubuntu.sh",
        "web/js/app.js",
    ):
        (base / rel).write_text("", encoding="utf-8")
    manifeste = {
        "schema_version": fabsuite_modes.CACHE_SCHEMA_LANCEUR,
        "raw_base": (
            "https://raw.githubusercontent.com/fablabloritz-coder/"
            f"Fablab-Suite/{'beta' if canal == 'beta' else 'main'}"
        ),
        "channel": canal,
        "version": version,
        "interface_sha256": (
            empreinte
            if empreinte is not None
            else hashlib.sha256(index.read_bytes()).hexdigest()
        ),
        "fingerprint": "abc",
        "file_count": 29,
    }
    (base / "cache-manifest.json").write_text(
        json.dumps(manifeste), encoding="utf-8"
    )
    return base


class AnalyseRaccourciTest(unittest.TestCase):
    def test_raccourci_stable_refuse_pour_le_canal_beta(self):
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
            props_lanceur(
                "https://raw.githubusercontent.com/fablabloritz-coder/"
                "Fablab-Suite/main/run_fabsuite_ssh.ps1"
            ),
            "beta",
            HOME,
        )
        self.assertTrue(analyse["needs_repair"])
        self.assertIn("canal", analyse["reasons"])
        self.assertEqual(analyse["channel"], "stable")
        self.assertFalse(analyse["channel_ok"])
        self.assertIn("canal stable", analyse["message"])
        self.assertIn("canal bêta", analyse["message"])
        self.assertEqual(analyse["reasons"], ["canal"])
        self.assertNotIn("autre dossier", analyse["message"])

    def test_raccourci_beta_conforme(self):
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
            props_lanceur(
                "https://raw.githubusercontent.com/fablabloritz-coder/"
                "Fablab-Suite/beta/run_fabsuite_ssh.ps1",
                branche="beta",
            ),
            "beta",
            HOME,
        )
        self.assertFalse(analyse["needs_repair"], analyse)
        self.assertEqual(analyse["reasons"], [])
        self.assertEqual(analyse["channel"], "beta")
        self.assertTrue(analyse["folder_ok"])

    def test_raccourci_stable_conforme(self):
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
            props_lanceur(
                "https://raw.githubusercontent.com/fablabloritz-coder/"
                "Fablab-Suite/main/run_fabsuite_ssh.ps1"
            ),
            "stable",
            HOME,
        )
        self.assertFalse(analyse["needs_repair"], analyse)
        self.assertEqual(analyse["channel"], "stable")

    def test_raccourci_vers_un_vieux_dossier_est_signale(self):
        vieux = props_lanceur(
            "E:\\ancien-dossier\\run_fabsuite_ssh.ps1",
            branche="beta",
            dossier="E:\\ancien-dossier",
        )
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(vieux, "beta", HOME)
        self.assertTrue(analyse["needs_repair"])
        self.assertIn("dossier", analyse["reasons"])
        self.assertFalse(analyse["folder_ok"])
        self.assertIn("autre dossier", analyse["message"])

    def test_raccourci_dossier_de_travail_ancien_est_signale(self):
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
            props_lanceur(
                "https://raw.githubusercontent.com/fablabloritz-coder/"
                "Fablab-Suite/beta/run_fabsuite_ssh.ps1",
                branche="beta",
                dossier="C:\\Users\\ancien\\Fablab-suite",
            ),
            "beta",
            HOME,
        )
        self.assertTrue(analyse["needs_repair"])
        self.assertIn("dossier", analyse["reasons"])

    def test_raccourci_sans_mise_a_jour_est_signale(self):
        analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
            props_lanceur(
                "https://raw.githubusercontent.com/fablabloritz-coder/"
                "Fablab-Suite/beta/run_fabsuite_ssh.ps1",
                branche="beta",
                update=False,
            ),
            "beta",
            HOME,
        )
        self.assertTrue(analyse["needs_repair"])
        self.assertIn("mise_a_jour", analyse["reasons"])


class ScriptRaccourciTest(unittest.TestCase):
    def test_script_beta_lance_la_branche_beta(self):
        script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
            Path("/tmp/FabLab Suite.lnk"), None, "beta"
        )
        self.assertIn(
            "Fablab-Suite/beta/run_fabsuite_ssh.ps1", script
        )
        self.assertIn("-Branch beta -Update", script)
        self.assertNotIn("Fablab-Suite/main/run_fabsuite_ssh.ps1", script)

    def test_script_stable_lance_main_sans_branche(self):
        script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
            Path("/tmp/FabLab Suite.lnk"), None, "stable"
        )
        self.assertIn(
            "Fablab-Suite/main/run_fabsuite_ssh.ps1", script
        )
        self.assertIn("-Update", script)
        self.assertNotIn("-Branch beta", script)


class EtatRaccourciTest(unittest.TestCase):
    def _backend(self, chemin, canal):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_path = lambda: chemin
        backend._raccourci_canal_serveur = canal
        backend.state = {"run_mode": "ssh"}
        return backend

    def test_detecte_un_raccourci_du_mauvais_canal(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            chemin.write_bytes(b"contenu")
            backend = self._backend(chemin, "beta")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.FabSuiteBackend,
                "_lire_raccourci_windows",
                staticmethod(
                    lambda _chemin: props_lanceur(
                        "https://raw.githubusercontent.com/fablabloritz-coder/"
                        "Fablab-Suite/main/run_fabsuite_ssh.ps1"
                    )
                ),
            ):
                etat = backend.desktop_shortcut_status()
        self.assertTrue(etat["exists"])
        self.assertTrue(etat["needs_repair"])
        self.assertEqual(etat["expected_channel"], "beta")
        self.assertEqual(etat["channel"], "stable")
        self.assertIn("canal", etat["reasons"])
        self.assertEqual(etat["repair_label"], "Réparer le raccourci")

    def test_detecte_un_raccourci_vers_un_vieux_dossier(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            chemin.write_bytes(b"contenu")
            backend = self._backend(chemin, "beta")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.FabSuiteBackend,
                "_lire_raccourci_windows",
                staticmethod(
                    lambda _chemin: props_lanceur(
                        "E:\\ancien\\run_fabsuite_ssh.ps1",
                        branche="beta",
                        dossier="E:\\ancien",
                    )
                ),
            ):
                etat = backend.desktop_shortcut_status()
        self.assertTrue(etat["needs_repair"])
        self.assertIn("dossier", etat["reasons"])
        self.assertFalse(etat["folder_ok"])

    def test_creation_utilise_le_canal_beta(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "FabLab Suite.lnk"
            backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
            backend._raccourci_path = lambda: chemin
            backend._raccourci_canal_serveur = "beta"
            backend._ecrire_icone_fabsuite = lambda: None
            backend.state = {"run_mode": "ssh"}
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.create_desktop_shortcut()
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["channel"], "beta")
        commande = lance.call_args[0][0]
        script = base64.b64decode(
            commande[commande.index("-EncodedCommand") + 1]
        ).decode("utf-16-le")
        self.assertIn("Fablab-Suite/beta/run_fabsuite_ssh.ps1", script)
        self.assertIn("-Branch beta -Update", script)


class CacheEtReparationTest(unittest.TestCase):
    def _backend(self, dossier_cache, canal="beta", run_mode="local"):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_canal_serveur = canal
        backend.state = {"run_mode": run_mode}
        backend._cache_gui_dossier = lambda: Path(dossier_cache)
        return backend

    def test_cache_stable_signale_pour_le_canal_beta(self):
        with tempfile.TemporaryDirectory() as dossier:
            etat = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
            self.assertTrue(etat["needs_repair"])
            self.assertEqual(etat["reason"], "absent")
            ecrire_cache(dossier, "stable")
            etat = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
            self.assertTrue(etat["needs_repair"])
            self.assertEqual(etat["reason"], "canal")
            self.assertEqual(etat["channel"], "stable")
            self.assertFalse(etat["matches_channel"])
            self.assertIn("canal stable", etat["message"])
            self.assertIn("canal bêta", etat["message"])

    def test_cache_beta_conforme(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            etat = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
            self.assertFalse(etat["needs_repair"], etat)
            self.assertTrue(etat["matches_channel"])
            self.assertEqual(etat["version"], "2.59")

    def test_cache_sans_version_lue_depuis_index(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            manifeste = Path(dossier) / "cache-manifest.json"
            donnees = json.loads(manifeste.read_text(encoding="utf-8"))
            donnees.pop("version", None)
            manifeste.write_text(json.dumps(donnees), encoding="utf-8")
            etat = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
        self.assertEqual(etat["version"], "2.59")
        self.assertFalse(etat["needs_repair"])

    def test_empreinte_differente_signalee(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta", empreinte="0" * 64)
            etat = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
        self.assertTrue(etat["needs_repair"])
        self.assertEqual(etat["reason"], "empreinte")

    def test_ancien_schema_ou_cache_incomplet_signale(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            manifeste = Path(dossier) / "cache-manifest.json"
            donnees = json.loads(manifeste.read_text(encoding="utf-8"))
            donnees["schema_version"] = 60
            manifeste.write_text(json.dumps(donnees), encoding="utf-8")
            ancien = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
            self.assertTrue(ancien["needs_repair"])
            self.assertEqual(ancien["reason"], "schema")

            donnees["schema_version"] = fabsuite_modes.CACHE_SCHEMA_LANCEUR
            manifeste.write_text(json.dumps(donnees), encoding="utf-8")
            (Path(dossier) / "fabsuite_ssh_gui.py").unlink()
            incomplet = fabsuite_ssh_gui.analyser_cache_lanceur(dossier, "beta")
            self.assertTrue(incomplet["needs_repair"])
            self.assertEqual(incomplet["reason"], "incomplet")
            self.assertIn("fabsuite_ssh_gui.py", incomplet["message"])

    def test_reparation_cache_lance_le_script_du_bon_canal(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            backend = self._backend(dossier, "beta")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.repair_launcher_cache()
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["channel"], "beta")
        self.assertIn("canal bêta", resultat["message"])
        commande = lance.call_args[0][0]
        script = base64.b64decode(
            commande[commande.index("-EncodedCommand") + 1]
        ).decode("utf-16-le")
        self.assertIn(
            "Fablab-Suite/beta/run_fabsuite_ssh.ps1", script
        )
        self.assertIn("-Branch beta -Update -RefreshOnly", script)

    def test_reparation_cache_hors_windows_refusee(self):
        with tempfile.TemporaryDirectory() as dossier:
            backend = self._backend(dossier, "beta")
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Linux"
            ):
                resultat = backend.repair_launcher_cache()
        self.assertFalse(resultat["ok"])
        self.assertIn("Windows", resultat["error"])

    def test_verification_au_demarrage_sans_serveur(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "stable")
            backend = self._backend(dossier, "beta")
            backend._raccourci_path = lambda: Path(dossier) / "FabLab Suite.lnk"
            backend.desktop_shortcut_status = lambda: {
                "available": False,
                "exists": False,
                "needs_repair": False,
                "channel": "beta",
                "channel_label": "bêta",
            }
            backend._local_helper_version = lambda: "2026-12-20-keycloak-v44"

            def pas_de_serveur():
                raise RuntimeError("Serveur non connecté")

            backend._require_connection = pas_de_serveur
            etat = backend.launcher_channel_status()
        self.assertTrue(etat["ok"])
        self.assertEqual(etat["expected_channel"], "beta")
        self.assertTrue(etat["needs_repair"])
        self.assertIn("cache", etat["problems"])
        self.assertNotIn("helper", etat["problems"])
        self.assertEqual(etat["cache"]["reason"], "canal")

    def test_reparation_helper_envoie_le_helper_du_canal(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            (Path(dossier) / "fabsuite-ubuntu.sh").write_text(
                'HELPER_VERSION="2026-12-20-keycloak-v44"\n', encoding="utf-8"
            )
            backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
            backend.state = {"run_mode": "ssh"}
            backend._raccourci_canal_serveur = "beta"
            backend._cache_gui_dossier = lambda: Path(dossier)
            backend._require_connection = lambda: None
            backend._resolve_remote_dir = lambda: "/home/steven/fabsuite-installer"
            appels = {"etat": 0, "helper": 0, "module": 0, "chemin": None}

            def etat_remote(dossier_distant):
                if dossier_distant.endswith("fablab-suite-beta"):
                    return {"helper_version": "2026-12-20-keycloak-v44"}
                versions = [
                    "2026-12-16-agent-chemins-v43",
                    "2026-12-20-keycloak-v44",
                ]
                return {
                    "helper_version": versions[min(appels["etat"], 1)],
                    "remote_writable": True,
                }

            backend._remote_helper_state = etat_remote
            # GUI ancien (helper stable v43) : le helper attendu pour la beta
            # reste v44, lu dans le cache du canal.
            backend._local_helper_version = lambda: "2026-12-16-agent-chemins-v43"

            def envoyer(dossier, helper_path=None):
                appels["helper"] += 1
                appels["etat"] = 1
                appels["chemin"] = str(helper_path or "")

            backend._upload_helper_script_only = envoyer
            backend._ensure_remote_backup_module = lambda _d: appels.__setitem__(
                "module", appels["module"] + 1
            )
            resultat = backend.repair_launcher_helper()
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(appels["helper"], 1)
        self.assertEqual(appels["module"], 1)
        self.assertEqual(appels["chemin"], str(Path(dossier) / "fabsuite-ubuntu.sh"))
        self.assertIn("mis à jour", resultat["message"])
        self.assertEqual(resultat["expected_version"], "2026-12-20-keycloak-v44")

    def test_helper_attendu_lu_dans_le_depot_du_canal_sur_le_serveur(self):
        # Cache local encore stable : le helper attendu pour la beta vient de
        # la copie du depot beta sur le serveur (`~/fablab-suite-beta`).
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "stable")
            backend = self._backend(dossier, "beta", run_mode="ssh")
            backend.remote_home = "/home/steven"
            backend._require_connection = lambda: None
            vus = []

            def etat_remote(dossier_distant):
                vus.append(dossier_distant)
                if dossier_distant == "/home/steven/fablab-suite-beta":
                    return {"helper_version": "2026-12-20-keycloak-v44"}
                return {"helper_version": ""}

            backend._remote_helper_state = etat_remote
            attendue, chemin = backend._helper_attendu_pour_canal("beta")
        self.assertEqual(attendue, "2026-12-20-keycloak-v44")
        self.assertIsNone(chemin)
        self.assertEqual(vus, ["/home/steven/fablab-suite-beta"])

    def test_verification_signale_un_helper_hors_canal(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_cache(dossier, "beta")
            (Path(dossier) / "fabsuite-ubuntu.sh").write_text(
                'HELPER_VERSION="2026-12-20-keycloak-v44"\n', encoding="utf-8"
            )
            backend = self._backend(dossier, "beta")
            backend._raccourci_path = lambda: Path(dossier) / "FabLab Suite.lnk"
            backend.desktop_shortcut_status = lambda: {
                "available": False,
                "exists": False,
                "needs_repair": False,
                "channel": "beta",
                "channel_label": "bêta",
            }
            backend._local_helper_version = lambda: "2026-12-16-agent-chemins-v43"
            backend._is_local_mode = lambda: False
            backend._require_connection = lambda: None
            backend._resolve_remote_dir = lambda: "/home/steven/fabsuite-installer"

            def etat_remote(dossier_distant):
                if dossier_distant.endswith("fablab-suite-beta"):
                    return {"helper_version": "2026-12-20-keycloak-v44"}
                return {"helper_version": "2026-12-16-agent-chemins-v43"}

            backend._remote_helper_state = etat_remote
            etat = backend.launcher_channel_status()
        self.assertTrue(etat["needs_repair"])
        self.assertEqual(etat["problems"], ["helper"])
        self.assertEqual(etat["helper"]["expected_version"], "2026-12-20-keycloak-v44")
        self.assertIn("canal bêta", etat["helper"]["message"])
        self.assertIn("attendu : 2026-12-20-keycloak-v44", etat["helper"]["message"])


class CanalRaccourciServeurTest(unittest.TestCase):
    def _lire(self, sortie):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh"}
        backend._require_connection = lambda: None
        backend._exec_remote_capture = lambda commande, **kwargs: (0, sortie)
        backend.beta_status()
        return backend

    def test_stable_actif_avec_beta_installee_demande_un_raccourci_stable(self):
        backend = self._lire(
            "stable_installed=1\nbeta_installed=1\nactive_channel=stable\n"
        )
        self.assertEqual(backend._raccourci_canal_serveur, "stable")
        self.assertEqual(backend._canal_raccourci(), "stable")

    def test_beta_active_demande_un_raccourci_beta(self):
        backend = self._lire(
            "stable_installed=1\nbeta_installed=1\nactive_channel=beta\n"
        )
        self.assertEqual(backend._raccourci_canal_serveur, "beta")
        self.assertEqual(backend._canal_raccourci(), "beta")

    def test_sans_canal_actif_la_beta_seule_installee_donne_beta(self):
        backend = self._lire("beta_installed=1\nactive_channel=\n")
        self.assertEqual(backend._raccourci_canal_serveur, "beta")

    def test_sans_canal_actif_le_stable_installe_prime(self):
        backend = self._lire(
            "stable_installed=1\nbeta_installed=1\nactive_channel=\n"
        )
        self.assertEqual(backend._raccourci_canal_serveur, "stable")


if __name__ == "__main__":
    unittest.main()
