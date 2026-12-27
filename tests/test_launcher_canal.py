"""Tests du raccourci Bureau et du canal du lanceur (interface 2.70).

Le raccourci cree par le GUI lance le helper du canal installe : la branche
`beta` quand la beta est installee, `main` sinon. S'il n'a pas de reseau, il
utilise explicitement le secours hors ligne (`-Offline`). Il detecte aussi un
raccourci qui pointe vers un autre dossier, un ancien script local ou le
mauvais canal, et propose une reparation en un clic. Le lanceur n'a plus de
cache persistant : l'interface est toujours telechargee dans un temporaire.
"""

import base64
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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


def ecrire_interface_courante(dossier, version="2.70", helper_version=None):
    """Fichiers de l'interface telechargee (ou du secours hors ligne)."""
    base = Path(dossier)
    (base / "web" / "js").mkdir(parents=True, exist_ok=True)
    (base / "web" / "index.html").write_text(
        f"interface v{version}", encoding="utf-8"
    )
    (base / "web" / "js" / "app.js").write_text("", encoding="utf-8")
    (base / "fabsuite_ssh_gui.py").write_text("", encoding="utf-8")
    helper = (
        f'HELPER_VERSION="{helper_version}"\n'
        if helper_version
        else "# sans version\n"
    )
    (base / "fabsuite-ubuntu.sh").write_text(helper, encoding="utf-8")
    return base


def props_lanceur_nouveau(url, branche="", dossier=HOME):
    """Arguments du raccourci v2.70 : telechargement avec repli hors ligne."""
    option = " -Branch beta" if branche else ""
    arguments = (
        '-NoProfile -ExecutionPolicy Bypass -Command "'
        "try { $src = Invoke-RestMethod '"
        + url
        + "' -TimeoutSec 20 } catch { "
        "Write-Host '[RESEAU] Pas de reseau : lancement de l''interface locale de secours...' -ForegroundColor Yellow; "
        "$f = Join-Path $env:LOCALAPPDATA 'FabSuite\\secours-hors-ligne\\run_fabsuite_ssh.ps1'; "
        "if (Test-Path $f) { & $f"
        + option
        + " -Offline } else { Write-Host '[ERREUR] ...' -ForegroundColor Red; exit 1 }; exit }; "
        "& ([scriptblock]::Create($src))"
        + option
        + ' -Update"'
    )
    return {
        "TargetPath": "powershell.exe",
        "Arguments": arguments,
        "WorkingDirectory": dossier,
    }


class AnalyseRaccourciTest(unittest.TestCase):
    def test_raccourci_nouveau_avec_repli_hors_ligne_accepte(self):
        for branche_url, canal, branche in (
            ("main", "stable", ""),
            ("beta", "beta", "beta"),
        ):
            analyse = fabsuite_ssh_gui.analyser_raccourci_lanceur(
                props_lanceur_nouveau(
                    "https://raw.githubusercontent.com/fablabloritz-coder/"
                    f"Fablab-Suite/{branche_url}/run_fabsuite_ssh.ps1",
                    branche=branche,
                ),
                canal,
                HOME,
            )
            self.assertFalse(analyse["needs_repair"], analyse)
            self.assertEqual(analyse["channel"], canal)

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

    def test_les_deux_raccourcis_basculent_sur_le_secours_hors_ligne(self):
        for canal in ("stable", "beta"):
            script = fabsuite_ssh_gui.FabSuiteBackend._script_raccourci(
                Path("/tmp/FabLab Suite.lnk"), None, canal
            )
            self.assertIn("try { $src = Invoke-RestMethod '", script)
            self.assertIn("-TimeoutSec 20", script)
            self.assertIn("catch {", script)
            self.assertIn("Secours-hors-ligne".lower(), script.lower())
            self.assertIn("run_fabsuite_ssh.ps1", script)
            self.assertIn("Test-Path $f", script)
            self.assertIn("-Offline; exit $LASTEXITCODE", script)
            self.assertIn("exit 1", script)
            if canal == "beta":
                self.assertIn("-Branch beta -Offline", script)
            else:
                self.assertNotIn("-Branch beta", script)


class EtatRaccourciTest(unittest.TestCase):
    def _backend(self, chemin, canal):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_path = lambda: chemin
        backend._raccourcis_epingles_paths = lambda: []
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
            backend._raccourcis_epingles_paths = lambda: []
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
        self.assertIn("secours-hors-ligne", script)
        self.assertIn("-Branch beta -Offline", script)

    def test_raccourci_epingle_ancien_est_detecte(self):
        with tempfile.TemporaryDirectory() as dossier:
            appdata = Path(dossier) / "AppData" / "Roaming"
            epingle = (
                appdata
                / "Microsoft"
                / "Internet Explorer"
                / "Quick Launch"
                / "User Pinned"
                / "TaskBar"
                / "FabLab Suite.lnk"
            )
            epingle.parent.mkdir(parents=True)
            epingle.write_bytes(b"contenu")
            bureau = Path(dossier) / "Desktop" / "FabLab Suite.lnk"
            bureau.parent.mkdir(parents=True)
            bureau.write_bytes(b"contenu")
            backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
            backend._raccourci_path = lambda: bureau
            backend._raccourci_canal_serveur = "stable"
            backend.state = {"run_mode": "ssh"}

            def lire(chemin):
                if Path(chemin) == epingle:
                    return props_lanceur(
                        "https://raw.githubusercontent.com/fablabloritz-coder/"
                        "Fablab-Suite/beta/run_fabsuite_ssh.ps1",
                        branche="beta",
                    )
                return props_lanceur_nouveau(
                    "https://raw.githubusercontent.com/fablabloritz-coder/"
                    "Fablab-Suite/main/run_fabsuite_ssh.ps1"
                )

            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.dict(
                fabsuite_ssh_gui.os.environ, {"APPDATA": str(appdata)}
            ), mock.patch.object(
                fabsuite_ssh_gui.FabSuiteBackend,
                "_lire_raccourci_windows",
                staticmethod(lire),
            ):
                etat = backend.desktop_shortcut_status()
        self.assertTrue(etat["needs_repair"])
        self.assertEqual(etat["pinned_shortcut"]["path"], str(epingle))
        self.assertEqual(len(etat["pinned"]), 1)
        self.assertIn("raccourci épinglé (barre des tâches)", etat["message"])
        self.assertIn("canal bêta", etat["message"])
        self.assertIn("canal stable", etat["message"])

    def test_creation_met_a_jour_le_raccourci_epingle(self):
        with tempfile.TemporaryDirectory() as dossier:
            appdata = Path(dossier) / "AppData" / "Roaming"
            epingle = (
                appdata
                / "Microsoft"
                / "Internet Explorer"
                / "Quick Launch"
                / "User Pinned"
                / "TaskBar"
                / "FabLab Suite.lnk"
            )
            epingle.parent.mkdir(parents=True)
            epingle.write_bytes(b"ancien")
            bureau = Path(dossier) / "Desktop" / "FabLab Suite.lnk"
            backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
            backend._raccourci_path = lambda: bureau
            backend._raccourci_canal_serveur = "stable"
            backend._ecrire_icone_fabsuite = lambda: None
            backend.state = {"run_mode": "ssh"}
            with mock.patch.object(
                fabsuite_ssh_gui.platform, "system", return_value="Windows"
            ), mock.patch.dict(
                fabsuite_ssh_gui.os.environ, {"APPDATA": str(appdata)}
            ), mock.patch.object(
                fabsuite_ssh_gui.subprocess, "run"
            ) as lance:
                lance.return_value = types.SimpleNamespace(
                    returncode=0, stdout="", stderr=""
                )
                resultat = backend.create_desktop_shortcut()
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(lance.call_count, 2)
        self.assertEqual(resultat["paths"], [str(bureau), str(epingle)])
        scripts = []
        for appel in lance.call_args_list:
            commande = appel[0][0]
            scripts.append(
                base64.b64decode(
                    commande[commande.index("-EncodedCommand") + 1]
                ).decode("utf-16-le")
            )
        self.assertIn(str(bureau), scripts[0])
        self.assertIn(str(epingle), scripts[1])
        for script in scripts:
            self.assertIn(
                "Fablab-Suite/main/run_fabsuite_ssh.ps1", script
            )
            self.assertNotIn("Fablab-Suite/beta/run_fabsuite_ssh.ps1", script)


class CanalLanceurSansCacheTest(unittest.TestCase):
    def _backend(self, dossier_interface, canal="beta", run_mode="local"):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._raccourci_canal_serveur = canal
        backend.state = {"run_mode": run_mode}
        backend._interface_courante_dossier = lambda: Path(dossier_interface)
        backend._resolve_local_installer_file = (
            lambda nom: Path(dossier_interface) / nom
        )
        return backend

    def _raccourci_sain(self):
        return {
            "available": False,
            "exists": False,
            "needs_repair": False,
            "channel": "beta",
            "channel_label": "bêta",
            "message": "",
            "reasons": [],
        }

    def test_verification_au_demarrage_sans_cache(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_interface_courante(
                dossier, helper_version="2026-12-20-keycloak-v44"
            )
            backend = self._backend(dossier, "beta", run_mode="local")
            backend.desktop_shortcut_status = self._raccourci_sain
            backend._local_helper_version = lambda: "2026-12-20-keycloak-v44"
            etat = backend.launcher_channel_status()
        self.assertTrue(etat["ok"])
        self.assertEqual(etat["expected_channel"], "beta")
        self.assertFalse(etat["needs_repair"], etat)
        self.assertEqual(etat["problems"], [])
        self.assertNotIn("cache", etat)

    def test_verification_signale_le_raccourci_sans_cache(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_interface_courante(
                dossier, helper_version="2026-12-20-keycloak-v44"
            )
            backend = self._backend(dossier, "beta", run_mode="local")
            backend.desktop_shortcut_status = lambda: {
                "available": True,
                "exists": True,
                "needs_repair": True,
                "channel": "stable",
                "channel_label": "stable",
                "message": "Le raccourci du Bureau ne suit pas le canal installé.",
                "reasons": ["canal"],
            }
            backend._local_helper_version = lambda: "2026-12-20-keycloak-v44"
            backend._is_local_mode = lambda: True
            backend._require_connection = lambda: (_ for _ in ()).throw(
                AssertionError("pas de serveur en mode local")
            )
            etat = backend.launcher_channel_status()
        self.assertTrue(etat["needs_repair"])
        self.assertEqual(etat["problems"], ["shortcut"])
        self.assertNotIn("cache", etat)
        self.assertNotIn("cache", etat["problems"])

    def test_reparation_helper_envoie_le_helper_de_l_interface_courante(self):
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_interface_courante(
                dossier, helper_version="2026-12-20-keycloak-v44"
            )
            backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
            backend.state = {"run_mode": "ssh"}
            backend._raccourci_canal_serveur = "beta"
            backend._interface_courante_dossier = lambda: Path(dossier)
            backend._resolve_local_installer_file = (
                lambda nom: Path(dossier) / nom
            )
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
            # GUI lance depuis une interface telechargee (ou secours) : le
            # helper du canal est dans cette interface, pas dans un cache.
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
        # Interface locale sans version de helper : le helper attendu pour la
        # beta vient de la copie du depot beta sur le serveur.
        with tempfile.TemporaryDirectory() as dossier:
            ecrire_interface_courante(dossier, helper_version=None)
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
            ecrire_interface_courante(
                dossier, helper_version="2026-12-20-keycloak-v44"
            )
            backend = self._backend(dossier, "beta", run_mode="ssh")
            backend.desktop_shortcut_status = self._raccourci_sain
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
        self.assertNotIn("cache", etat)
        self.assertEqual(
            etat["helper"]["expected_version"], "2026-12-20-keycloak-v44"
        )
        self.assertIn("canal bêta", etat["helper"]["message"])
        self.assertIn(
            "attendu : 2026-12-20-keycloak-v44", etat["helper"]["message"]
        )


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
