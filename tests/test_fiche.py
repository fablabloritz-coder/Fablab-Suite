"""Tests de la fiche d'état de l'installation (source unique)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_demarrage as demarrage  # noqa: E402
import fabsuite_fiche as fiche  # noqa: E402
import fabsuite_modes as modes  # noqa: E402
from fabsuite_health import _find_container  # noqa: E402

SNAP = "unix:///run/snap.docker/docker.sock"
VERSIONS = {
    "fabhome": "1.56.2",
    "fabtrack": "2.33.0",
    "pretgo": "1.40.0",
    "fabboard": "3.43.0",
    "fabinventory": "2.25.1",
}


def _conteneur(nom, port, socket=SNAP):
    return {
        "socket": socket,
        "name": nom,
        "state": "running",
        "status": "Up 2 hours (healthy)",
        "ports": f"0.0.0.0:{port}->{port}/tcp",
        "image": f"{nom}:latest",
    }


def _http_sains():
    return {
        app_id: {
            "ok": True,
            "version": version,
            "health_ok": True,
            "error": "",
            "hote": "127.0.0.1",
        }
        for app_id, version in VERSIONS.items()
    }


class FicheContenuTest(unittest.TestCase):
    def test_fiche_stable_contient_tout_ce_qu_il_faut(self):
        env = {
            "DOCKER_HOST": SNAP,
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        resultat = fiche.construire_fiche(env, "/home/steven/fablab-suite/", "stable")
        self.assertEqual(resultat["schema"], 1)
        self.assertEqual(resultat["channel"], "stable")
        self.assertEqual(resultat["docker_host"], SNAP)
        self.assertEqual(resultat["install_dir"], "/home/steven/fablab-suite")
        self.assertEqual(fiche.valider_fiche(resultat), "")
        for app_id, port in (
            ("fabhome", 3001),
            ("fabtrack", 5555),
            ("pretgo", 5000),
            ("fabboard", 5580),
            ("fabinventory", 5590),
        ):
            entree = resultat["apps"][app_id]
            self.assertEqual(entree["container"], app_id)
            self.assertEqual(entree["port"], port)
            self.assertEqual(entree["local_url"], f"http://127.0.0.1:{port}")
            self.assertTrue(entree["public_url"].startswith("http://"))
            self.assertTrue(entree["health_url"].startswith(f"http://127.0.0.1:{port}"))
            self.assertTrue(entree["manifest_url"].endswith("/api/fabsuite/manifest"))
        inv = resultat["apps"]["fabinventory"]
        self.assertEqual(inv["health_url"], "http://127.0.0.1:5590/admin/login")
        self.assertEqual(inv["health_kind"], "page")
        self.assertEqual(resultat["apps"]["fabhome"]["health_kind"], "json")

    def test_fiche_beta_utilise_noms_et_ports_beta(self):
        env = {"DOCKER_HOST": SNAP}
        resultat = fiche.construire_fiche(env, "/home/steven/fablab-suite-beta", "beta")
        self.assertEqual(resultat["channel"], "beta")
        for entree in resultat["apps"].values():
            self.assertTrue(entree["container"].endswith("-beta"))
            self.assertGreaterEqual(entree["port"], 3101)
        self.assertEqual(resultat["apps"]["fabinventory"]["health_url"].split(":")[-1],
                         "5690/admin/login")


class FicheFichierTest(unittest.TestCase):
    def test_aller_retour_atomique_et_refus_d_une_fiche_abimee(self):
        f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable")
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "sous" / "fabsuite-install-state.json"
            fiche.ecrire_fiche(f, str(chemin))
            lue, erreur = fiche.lire_fiche(str(chemin))
            self.assertEqual(erreur, "")
            self.assertEqual(lue["apps"]["fabhome"]["port"], 3001)
            self.assertTrue(chemin.read_text(encoding="utf-8").endswith("\n"))
            abimee = json.loads(chemin.read_text(encoding="utf-8"))
            abimee["channel"] = "inconnu"
            chemin.write_text(json.dumps(abimee), encoding="utf-8")
            self.assertIsNone(fiche.lire_fiche(str(chemin))[0])
            with self.assertRaises(ValueError):
                fiche.ecrire_fiche(abimee, str(chemin))

    def test_outils_optionnels_dans_la_fiche_et_ids_futurs(self):
        outils = [
            {
                "id": "healthchecks",
                "label": "Healthchecks",
                "containers": ["healthchecks"],
                "port": 5803,
                "local_url": "http://127.0.0.1:5803",
                "health_url": "http://127.0.0.1:5803/health/",
                "health_kind": "http",
                "description": "Surveille les tâches prévues : sauvegardes et reboot.",
            },
            {
                "id": "scrutiny",
                "label": "Scrutiny",
                "containers": ["scrutiny", "scrutiny-collector"],
                "port": None,
                "local_url": "",
                "health_url": "",
                "health_kind": "container",
                "description": "Surveille la santé du disque.",
            },
        ]
        resultat = fiche.construire_fiche(
            {"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable", outils=outils
        )
        self.assertEqual(fiche.valider_fiche(resultat), "")
        self.assertEqual([o["id"] for o in resultat["outils"]], ["healthchecks", "scrutiny"])
        self.assertEqual(resultat["outils"][0]["description"], "Surveille les tâches prévues : sauvegardes et reboot.")
        self.assertNotIn("glitchtip", [o["id"] for o in resultat["outils"]])
        self.assertNotIn("outils", fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt", "stable"))

    def test_description_outil_optionnelle_validee_et_preservee(self):
        modele = {
            "id": "dozzle",
            "label": "Dozzle",
            "containers": ["dozzle"],
            "port": 5801,
            "local_url": "http://127.0.0.1:5801",
            "health_url": "http://127.0.0.1:5801/healthcheck",
            "health_kind": "http",
            "description": "Affiche les journaux des conteneurs, sans terminal.",
        }
        self.assertEqual(fiche.valider_outils([modele]), "")
        self.assertEqual(fiche.valider_outils([dict(modele, description="")]), "")
        sans_description = {k: v for k, v in modele.items() if k != "description"}
        self.assertEqual(fiche.valider_outils([sans_description]), "")
        resultat = fiche.construire_fiche(
            {"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable", outils=[modele]
        )
        self.assertEqual(resultat["outils"][0]["description"], modele["description"])
        for invalide in (123, "x" * 201, "ligne\nsuivante"):
            with self.subTest(description=invalide):
                self.assertNotEqual(
                    fiche.valider_outils([dict(modele, description=invalide)]), ""
                )
        inconnu = dict(modele, id="outil_inconnu")
        self.assertIn("inconnu", fiche.valider_outils([inconnu]))

    def test_fiche_refuse_des_outils_invalides(self):
        modele = {
            "id": "glitchtip",
            "label": "GlitchTip",
            "containers": ["glitchtip-web"],
            "port": 5800,
            "local_url": "http://127.0.0.1:5800",
            "health_url": "http://127.0.0.1:5800/_health/",
            "health_kind": "http",
        }
        cas = []
        cas.append(dict(modele, id="inconnu"))
        cas.append(dict(modele, containers=[""]))
        cas.append(dict(modele, health_url="ftp://127.0.0.1:5800/_health/"))
        cas.append(dict(modele, local_url="http://127.0.0.1:5801"))
        # Doublon
        self.assertIn("double", fiche.valider_outils([modele, dict(modele)]))
        for outil in cas:
            with self.subTest(outil=outil.get("id")):
                self.assertNotEqual(fiche.valider_outils([outil]), "")
        hors_liste = dict(
            modele,
            backup={
                "kind": "pg_dump",
                "container": "glitchtip-postgres",
                "database": "glitchtip",
                "user": "glitchtip",
                "dir": "/home/steven/glitchtip/backups",
            },
        )
        self.assertIn("hors liste", fiche.valider_outils([hors_liste]))
        reset_hors_liste = dict(
            modele,
            reinitialisation={
                "kind": "django",
                "container": "autre-web",
                "account": "admin@example.org",
                "file": "/home/steven/glitchtip/identifiants-admin.txt",
            },
        )
        self.assertIn("hors liste", fiche.valider_outils([reset_hors_liste]))
        comptes_valides = dict(
            modele,
            comptes={"fichier": "/home/steven/dozzle/identifiants.txt"},
        )
        self.assertEqual(fiche.valider_outils([comptes_valides]), "")
        comptes_invalides = dict(modele, comptes={"fichier": "identifiants.txt"})
        self.assertIn("fichier de comptes", fiche.valider_outils([comptes_invalides]))
        self.assertIn("comptes invalides", fiche.valider_outils([dict(modele, comptes="x")]))
        backup_windows = dict(
            modele,
            backup={
                "kind": "pg_dump",
                "container": "glitchtip-web",
                "database": "glitchtip",
                "user": "glitchtip",
                "dir": r"C:\temp\backups",
            },
        )
        with mock.patch.object(fiche.os, "name", "posix"):
            self.assertIn(
                "dossier de sauvegarde", fiche.valider_outils([backup_windows])
            )
        f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt", "stable")
        f["outils"] = [hors_liste]
        self.assertNotEqual(fiche.valider_fiche(f), "")

    def test_reinitialisation_accepte_trois_methodes_et_refuse_les_invalides(self):
        base = {
            "label": "Outil",
            "health_kind": "http",
        }
        dozzle = dict(
            base,
            id="dozzle",
            label="Dozzle",
            containers=["dozzle"],
            port=5801,
            local_url="http://127.0.0.1:5801",
            health_url="http://127.0.0.1:5801/healthcheck",
            reinitialisation={
                "kind": "bcrypt_yaml",
                "container": "dozzle",
                "account": "dozzle_efae43",
                "file": "/home/steven/dozzle/identifiants.txt",
                "users_file": "/home/steven/dozzle/data/users.yml",
                "login_path": "/api/token",
            },
        )
        beszel = dict(
            base,
            id="beszel",
            label="Beszel",
            containers=["beszel", "beszel-agent"],
            port=5802,
            local_url="http://127.0.0.1:5802",
            health_url="http://127.0.0.1:5802/api/health",
            reinitialisation={
                "kind": "pocketbase",
                "container": "beszel",
                "account": "admin@servlefchr.local",
                "file": "/home/steven/beszel/identifiants.txt",
            },
        )
        healthchecks = dict(
            base,
            id="healthchecks",
            label="Healthchecks",
            containers=["healthchecks"],
            port=5803,
            local_url="http://127.0.0.1:5803",
            health_url="http://127.0.0.1:5803/health",
            reinitialisation={
                "kind": "django",
                "container": "healthchecks",
                "account": "s.lefrancois54@gmail.com",
                "file": "/home/steven/healthchecks/identifiants-admin.txt",
                "workdir": "/opt/healthchecks",
            },
        )
        valides = [dozzle, beszel, healthchecks]
        self.assertEqual(fiche.valider_outils(valides), "")
        construite = fiche.construire_fiche(
            {"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable", outils=valides
        )
        self.assertEqual(fiche.valider_fiche(construite), "")
        invalides = [
            (dict(dozzle, reinitialisation=dict(dozzle["reinitialisation"], kind="inconnu")), "type de reinitialisation"),
            (dict(healthchecks, reinitialisation=dict(healthchecks["reinitialisation"], workdir="relatif")), "dossier de travail"),
            (dict(dozzle, reinitialisation={k: v for k, v in dozzle["reinitialisation"].items() if k != "users_file"}), "fichier utilisateurs"),
            (dict(dozzle, reinitialisation=dict(dozzle["reinitialisation"], users_file="users.yml")), "fichier utilisateurs"),
            (dict(dozzle, reinitialisation=dict(dozzle["reinitialisation"], login_path="api/token")), "chemin de connexion"),
            (dict(dozzle, reinitialisation=dict(dozzle["reinitialisation"], account="../root")), "compte de reinitialisation"),
        ]
        for outil, attendu in invalides:
            with self.subTest(outil=outil.get("id"), attendu=attendu):
                self.assertIn(attendu, fiche.valider_outils([outil]))
        sans_url = dict(
            beszel,
            port=None,
            local_url="",
            health_url="",
            health_kind="container",
        )
        self.assertIn("URL locale absente", fiche.valider_outils([sans_url]))

    def test_regenerer_lit_outils_json_a_cote_du_fichier_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            env_file = racine / "fabsuite-ubuntu.env"
            env_file.write_text(f"DOCKER_HOST={SNAP}\n", encoding="utf-8")
            outils = [
                {
                    "id": "diun",
                    "label": "Diun",
                    "containers": ["diun"],
                    "port": None,
                    "local_url": "",
                    "health_url": "",
                    "health_kind": "container",
                }
            ]
            (racine / "outils.json").write_text(json.dumps(outils), encoding="utf-8")
            cible = racine / "fabsuite-install-state.json"
            fiche.regenerer_fiche(str(env_file), channel="stable", fiche_path=str(cible))
            lue, erreur = fiche.lire_fiche(str(cible))
            self.assertEqual(erreur, "")
            self.assertEqual(lue["outils"], outils)

    def test_regenerer_lit_outils_json_canonique_pour_un_env_beta(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            dossier_beta = racine / "fablab-suite-beta"
            dossier_beta.mkdir()
            env_file = dossier_beta / "beta.env"
            env_file.write_text(f"DOCKER_HOST={SNAP}\n", encoding="utf-8")
            installeur = racine / "fabsuite-installer"
            installeur.mkdir()
            outils = [
                {
                    "id": "diun",
                    "label": "Diun",
                    "containers": ["diun"],
                    "port": None,
                    "local_url": "",
                    "health_url": "",
                    "health_kind": "container",
                }
            ]
            (installeur / "outils.json").write_text(
                json.dumps(outils), encoding="utf-8"
            )
            cible = racine / "fabsuite-install-state.json"
            with mock.patch.object(
                fiche.os.path,
                "expanduser",
                lambda chemin: (
                    str(racine / chemin[2:]) if chemin.startswith("~/") else chemin
                ),
            ):
                fiche.regenerer_fiche(
                    str(env_file), channel="beta", fiche_path=str(cible)
                )
            lue, erreur = fiche.lire_fiche(str(cible))
            self.assertEqual(erreur, "")
            self.assertEqual(lue["outils"], outils)

    def test_cli_regenerer_lit_le_marqueur_et_ecrit_la_fiche(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            env_file = racine / "fabsuite-ubuntu.env"
            env_file.write_text(
                f"DOCKER_HOST={SNAP}\nINSTALL_DIR=$HOME/fablab-suite\n",
                encoding="utf-8",
            )
            marqueur = racine / "fabsuite-active-channel"
            marqueur.write_text("stable\n", encoding="utf-8")
            cible = racine / "fabsuite-install-state.json"
            code = fiche.main(
                [
                    "regenerer",
                    "--env-file",
                    str(env_file),
                    "--marqueur",
                    str(marqueur),
                    "--fiche",
                    str(cible),
                ]
            )
            self.assertEqual(code, 0)
            lue, erreur = fiche.lire_fiche(str(cible))
            self.assertEqual(erreur, "")
            self.assertEqual(lue["channel"], "stable")
            self.assertEqual(lue["docker_host"], SNAP)
            code = fiche.main(["lire", "--fiche", str(cible)])
            self.assertEqual(code, 0)

    def test_script_python_executable_et_syntaxe_valide(self):
        resultat = subprocess.run(
            [sys.executable, str(ROOT / "fabsuite_fiche.py"), "--help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("regenerer", resultat.stdout)


class FicheValidationTest(unittest.TestCase):
    def test_cli_refuse_une_fiche_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "fabsuite-install-state.json"
            chemin.write_text('{"schema": 1, "channel": "stable"}', encoding="utf-8")
            resultat = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "fabsuite_demarrage.py"),
                    "--json",
                    "--fiche",
                    str(chemin),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(resultat.returncode, 1)
            self.assertIn(
                "Fiche d'état illisible", json.loads(resultat.stdout)["summary"]
            )
            self.assertEqual(
                demarrage.valider_fiche_chargee({"schema": 1}),
                "canal absent ou invalide",
            )

    def test_conteneur_compose_prefixe_reconnu_sans_confondre_beta(self):
        f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable")
        self.assertIsNotNone(
            _find_container([{"name": "fabsuite-fabhome-1"}], "fabhome", f)
        )
        self.assertIsNone(
            _find_container([{"name": "fabhome-beta"}], "fabhome", f)
        )
        fb = fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt/fablab-suite-beta", "beta")
        self.assertIsNotNone(
            _find_container([{"name": "fabsuite-fabhome-beta-1"}], "fabhome", fb)
        )


class FicheSourceUniqueTest(unittest.TestCase):
    def _ecrire_versions(self, dossier):
        for app_id, version in VERSIONS.items():
            chemin = Path(dossier) / modes.APP_VERSION_FILES[app_id]
            chemin.parent.mkdir(parents=True, exist_ok=True)
            chemin.write_text(f'APP_VERSION = "{version}"\n', encoding="utf-8")

    def test_interroger_fiche_tape_aux_adresses_exactes_de_la_fiche(self):
        f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, "/opt/fablab-suite", "stable")
        f["apps"]["fabhome"]["health_url"] = "http://127.0.0.1:3999/sonde/perso"
        f["apps"]["fabinventory"]["health_url"] = "http://127.0.0.1:5999/admin/login"
        appels_json = []
        appels_page = []

        def faux_json(url, timeout=4):
            appels_json.append(url)
            if url.endswith("/api/fabsuite/manifest"):
                return True, {"version": "1.0.0"}, ""
            if url.endswith("/sonde/perso"):
                return True, {"status": "ok"}, ""
            return True, {"status": "ok"}, ""

        def faux_sonde(url, timeout=4):
            appels_page.append(url)
            return True, ""

        with mock.patch.object(demarrage, "_get_json", faux_json), mock.patch.object(
            demarrage, "_sonde_http", faux_sonde
        ):
            resultat = demarrage.interroger_fiche(f)

        self.assertIn("http://127.0.0.1:3999/sonde/perso", appels_json)
        self.assertIn("http://127.0.0.1:5999/admin/login", appels_page)
        self.assertNotIn("http://127.0.0.1:5999/api/fabsuite/health", appels_json)
        self.assertTrue(all(r["ok"] and r["health_ok"] for r in resultat.values()))

    def test_analyser_fiche_impose_conteneur_et_port_de_la_fiche(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._ecrire_versions(tmp)
            f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, tmp, "stable")
            f["apps"]["fabhome"]["container"] = "fabhome-perso"
            f["apps"]["fabhome"]["port"] = 3999
            conteneurs = [_conteneur("fabhome-perso", 3999)]
            conteneurs += [
                _conteneur(app_id, f["apps"][app_id]["port"])
                for app_id in ("fabtrack", "pretgo", "fabboard", "fabinventory")
            ]
            rapport = demarrage.analyser_fiche(f, conteneurs, _http_sains())
            self.assertEqual(rapport["state"], "ok")
            fabhome = next(a for a in rapport["apps"] if a["app"] == "fabhome")
            self.assertEqual(fabhome["port"], 3999)
            self.assertEqual(fabhome["state"], "ok")
            # L'ancien nom recalcule par le code n'est pas utilise.
            autres = [
                c for c in conteneurs if c["name"] != "fabhome-perso"
            ] + [_conteneur("fabhome", 3001)]
            rapport2 = demarrage.analyser_fiche(f, autres, _http_sains())
            fabhome2 = next(a for a in rapport2["apps"] if a["app"] == "fabhome")
            self.assertEqual(fabhome2["state"], "blocked")
            self.assertIn("absent", fabhome2["cause"])

    def test_verifier_fiche_utilise_le_moteur_de_la_fiche(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._ecrire_versions(tmp)
            f = fiche.construire_fiche(
                {"DOCKER_HOST": SNAP}, tmp, "stable", docker_host="unix:///moteur/fiche.sock"
            )
            conteneurs = [
                _conteneur(
                    app_id,
                    f["apps"][app_id]["port"],
                    socket="unix:///moteur/fiche.sock",
                )
                for app_id in VERSIONS
            ]
            with mock.patch.object(
                demarrage, "_lire_conteneurs", return_value=conteneurs
            ) as lire, mock.patch.object(
                demarrage, "interroger_fiche", return_value=_http_sains()
            ) as interroger:
                rapport = demarrage.verifier_fiche(f, timeout=2)
        lire.assert_called_once()
        self.assertEqual(lire.call_args[0][0], "unix:///moteur/fiche.sock")
        interroger.assert_called_once_with(f, 2)
        self.assertEqual(rapport["engine"], "unix:///moteur/fiche.sock")
        self.assertEqual(rapport["state"], "ok")
        self.assertTrue(rapport["from_fiche"])

    def test_regression_beta_dormante_et_fiche_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._ecrire_versions(tmp)
            f = fiche.construire_fiche({"DOCKER_HOST": SNAP}, tmp, "stable")
            conteneurs = [
                _conteneur(app_id, f["apps"][app_id]["port"])
                for app_id in VERSIONS
            ]
            # Conteneur beta arrete laisse sur le serveur : pas une erreur beta.
            beta = _conteneur("fabinventory-beta", 5690)
            beta["state"] = "exited"
            beta["status"] = "Exited (0)"
            conteneurs.append(beta)
            rapport = demarrage.analyser_fiche(f, conteneurs, _http_sains())
            self.assertEqual(rapport["state"], "ok")
            self.assertNotIn("bêta", rapport["summary"])
            self.assertNotIn("beta", rapport["summary"])


class SondeHttpTest(unittest.TestCase):
    def test_un_401_prouve_que_l_application_repond(self):
        erreur = urllib.error.HTTPError(
            "http://127.0.0.1:5590/api/fabsuite/health",
            401,
            "Unauthorized",
            {},
            None,
        )
        with mock.patch.object(
            demarrage.urllib.request, "urlopen", side_effect=erreur
        ):
            ok, message = demarrage._sonde_http(
                "http://127.0.0.1:5590/api/fabsuite/health", 4
            )
        self.assertTrue(ok, message)

    def test_un_500_reste_une_erreur(self):
        erreur = urllib.error.HTTPError(
            "http://127.0.0.1:5590/admin/login", 500, "Erreur", {}, None
        )
        with mock.patch.object(
            demarrage.urllib.request, "urlopen", side_effect=erreur
        ):
            ok, message = demarrage._sonde_http(
                "http://127.0.0.1:5590/admin/login", 4
            )
        self.assertFalse(ok)
        self.assertIn("500", message)


if __name__ == "__main__":
    unittest.main()
