"""Audit de l'etat d'installation : chaque information est lue une seule fois.

Huit categories sont couvertes, avec au moins un test par categorie : ports,
conteneurs et projets, moteur Docker, canal actif, adresses et URL, sondes et
caches, erreurs sans preuve, fichiers d'un autre dossier. Les tests figent le
contrat : le helper et le GUI lisent la fiche d'etat ou le registre
`fabsuite_modes`, sans recopier une valeur d'installation.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_demarrage
import fabsuite_fiche
import fabsuite_modes as modes
import fabsuite_repairs
import fabsuite_ssh_gui
import suite_entretien
import suite_tests

ROOT = Path(__file__).resolve().parent.parent


def _fiche(docker_host="unix:///run/snap.docker/docker.sock", channel="stable"):
    conteneurs = {app["id"]: app["id"] for app in modes.APPS}
    if channel == "beta":
        conteneurs = {
            app["id"]: f"{app['id']}{modes.CONTAINER_BETA_SUFFIX}"
            for app in modes.APPS
        }
    apps = {}
    for app in modes.APPS:
        port = app["port"] + (modes.PORT_OFFSET_BETA if channel == "beta" else 0)
        local = f"http://127.0.0.1:{port}"
        chemin = modes.SONDES_PUBLIQUES.get(app["id"], modes.CHEMIN_SANTE_SUITE)
        apps[app["id"]] = {
            "id": app["id"],
            "label": app["label"],
            "container": conteneurs[app["id"]],
            "port": port,
            "local_url": local,
            "public_url": local,
            "health_url": f"{local}{chemin}",
            "health_kind": "page" if app["id"] in modes.SONDES_PUBLIQUES else "json",
            "manifest_url": f"{local}{modes.CHEMIN_MANIFESTE_SUITE}",
        }
    return {
        "schema": 1,
        "channel": channel,
        "docker_host": docker_host,
        "install_dir": "/home/fablab/fablab-suite",
        "apps": apps,
    }


def _backend():
    backend = fabsuite_ssh_gui.FabSuiteBackend()
    backend._is_local_mode = lambda: False
    backend._require_connection = lambda: None
    return backend


class CategoriesAuditTest(unittest.TestCase):
    def test_01_ports_lus_dans_la_fiche_et_le_registre(self):
        attendus = {
            app["id"]: app["port"] for app in modes.APPS
        }
        self.assertEqual(
            {app: data["port"] for app, data in suite_tests.APPS.items()},
            attendus,
        )
        template = (
            ROOT / "scripts/modeles/fabsuite-ubuntu.sh.in"
        ).read_text(encoding="utf-8")
        debut = template.index("run_audit() {")
        fin = template.index("run_cleanup_safe() {", debut)
        audit = template[debut:fin]
        self.assertIn("fiche_valeur_app @@APP_ID_FABHOME@@ port", audit)
        self.assertIn("_audit_ports_motif=", audit)
        self.assertNotIn("':@@APP_PORT_FABHOME@@|", audit)
        backend = _backend()
        fiche = _fiche()
        fiche["apps"]["fabhome"]["health_url"] = "http://127.0.0.1:3999/sonde-exacte"
        commandes = []

        def exec_capture(commande, **kwargs):
            commandes.append(commande)
            if "getent" in commande:
                return 0, ""
            return 0, "200"

        backend._exec_remote_capture = exec_capture
        backend._repair_server_ip = lambda: "192.168.1.50"
        backend._repair_public_ip = lambda: "203.0.113.9"
        backend._repair_dns = lambda noms: {
            "mawheart.fr": ["203.0.113.9"],
            "fabhome.mawheart.fr": ["203.0.113.9"],
        }
        backend._repair_router_container = lambda fiche=None: ""
        domaine = backend._repair_domain(
            {"FABSUITE_DOMAINE": "mawheart.fr", modes.ENV_NPM_ADMIN_PORT: "8181"},
            fiche,
        )
        self.assertEqual(domaine["router_port"], 8181)
        self.assertEqual(domaine["suite_port"], fiche["apps"]["fabhome"]["port"])
        self.assertTrue(
            any("http://127.0.0.1:8181/" in c for c in commandes), commandes
        )
        self.assertTrue(
            any("http://127.0.0.1:3999/sonde-exacte" in c for c in commandes),
            commandes,
        )

    def test_02_conteneurs_et_projets_lus_dans_la_fiche(self):
        backend = _backend()
        fiche = _fiche()
        fiche["apps"]["fabhome"]["container"] = "ma-maison"
        details = [
            {
                "name": "ma-maison",
                "app": "fabhome",
                "project": "",
                "ports": ["3901"],
                "state": "exited",
            }
        ]
        noms = backend._repair_current_container_names(details, {}, fiche)
        self.assertEqual(noms, {"ma-maison"})
        self.assertTrue(
            backend._repair_est_suite(
                {
                    "name": "ma-maison",
                    "image": "autre:latest",
                    "project": "inconnu",
                    "working_dir": "/opt/autre",
                },
                fiche,
            )
        )
        self.assertFalse(
            backend._repair_est_suite(
                {"name": "apache", "image": "httpd", "project": "web"}
            )
        )
        self.assertIn(modes.PROJET_STABLE, modes.MARQUES_SUITE)
        commandes = []

        def exec_capture(commande, **kwargs):
            commandes.append(commande)
            return (
                0,
                "DOCKER|1\n"
                f"CAND|{fiche['docker_host']}|1|1|ma-maison,apache\n",
            )

        backend._exec_remote_capture = exec_capture
        candidats = backend._repair_docker_candidates({}, fiche)
        self.assertEqual(candidats["current"], fiche["docker_host"])
        self.assertEqual(candidats["candidates"][0]["suite_count"], 1)
        template = (
            ROOT / "scripts/modeles/fabsuite-ubuntu.sh.in"
        ).read_text(encoding="utf-8")
        self.assertIn('fiche_valeur_app @@APP_ID_FABHOME@@ container', template)
        self.assertNotIn(
            "local containers=(@@APP_ID_FABHOME@@ @@APP_ID_FABTRACK@@", template
        )

    def test_03_moteur_docker_lu_dans_la_fiche(self):
        backend = _backend()
        fiche = _fiche(docker_host="unix:///run/docker.sock")
        commandes = []
        backend._exec_remote_capture = (
            lambda commande, **kwargs: (commandes.append(commande) or (0, "{}"))
        )
        backend._repair_all_container_ports(fiche)
        self.assertTrue(
            any(
                "export DOCKER_HOST=unix:///run/docker.sock" in c
                for c in commandes
            ),
            commandes,
        )
        template = (
            ROOT / "scripts/modeles/fabsuite-ubuntu.sh.in"
        ).read_text(encoding="utf-8")
        self.assertIn("fiche_moteur_docker", template)
        self.assertIn('source="fiche d\'etat"', template)
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier)
            chemin = home / "fabsuite-install-state.json"
            fiche_ecrite = _fiche(docker_host="unix:///run/autre.sock")
            chemin.write_text(json.dumps(fiche_ecrite), encoding="utf-8")
            env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("DOCKER_HOST", "FABSUITE_FICHE_FILE")
            }
            env["FABSUITE_FICHE_FILE"] = str(chemin)
            with mock.patch.dict(os.environ, env, clear=True):
                resultat = suite_entretien._environnement_docker()
            self.assertEqual(
                resultat.get("DOCKER_HOST"), "unix:///run/autre.sock"
            )
            # Le controle de demarrage lance avec le seul fichier d'env lit
            # aussi le moteur dans la fiche.
            installeur = home / "fabsuite-installer"
            installeur.mkdir()
            env_file = installeur / modes.FICHIER_ENV
            env_file.write_text("", encoding="utf-8")
            vus = []
            with mock.patch.object(
                fabsuite_demarrage,
                "collecter_conteneurs",
                lambda moteur: vus.append(moteur) or [],
            ), mock.patch.object(
                fabsuite_demarrage, "interroger_apps", return_value={}
            ):
                rapport = fabsuite_demarrage.verifier_canal(str(env_file))
            self.assertEqual(vus, ["unix:///run/autre.sock"])
            self.assertEqual(rapport["engine"], "unix:///run/autre.sock")
        # Fiche et .env divergent apres une bascule de moteur : la sante
        # regenere la fiche au lieu de garder l'ancien moteur.
        backend = _backend()
        backend.remote_home = "/home/fablab"
        backend._ensure_remote_fiche_module = (
            lambda remote_dir: "/opt/fabsuite/fabsuite_fiche.py"
        )
        commandes = []
        ancienne = _fiche(docker_host="unix:///run/snap.docker/docker.sock")
        nouvelle = _fiche(docker_host="unix:///run/docker.sock")
        regenere = {"ok": False}

        def exec_capture(commande, **kwargs):
            commandes.append(commande)
            if commande.startswith("cat ") and "fabsuite-active-channel" in commande:
                return 0, "stable\n"
            if commande.startswith("cat ") and "fabsuite-install-state.json" in commande:
                return 0, json.dumps(nouvelle if regenere["ok"] else ancienne)
            if "regenerer" in commande:
                regenere["ok"] = True
                return 0, json.dumps(nouvelle)
            return 0, ""

        backend._exec_remote_capture = exec_capture
        fiche_lue, note = backend._health_fiche(
            "/home/fablab/fabsuite-installer",
            "/home/fablab/fabsuite-installer/fabsuite-ubuntu.env",
            "DOCKER_HOST=unix:///run/docker.sock\n",
        )
        self.assertEqual(fiche_lue["docker_host"], "unix:///run/docker.sock")
        self.assertIn("régénérée", note)
        self.assertTrue(
            any("regenerer" in c for c in commandes), commandes
        )

    def test_04_canal_actif_marqueur_puis_fiche(self):
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier)
            (home / "fabsuite-installer").mkdir()
            env_file = home / "fabsuite-installer" / modes.FICHIER_ENV
            env_file.write_text("", encoding="utf-8")
            marqueur = home / modes.FICHIER_MARQUEUR_CANAL
            fiche = home / modes.FICHIER_FICHE_INSTALLATION
            beta_running = [
                {"name": f"fabhome{modes.CONTAINER_BETA_SUFFIX}", "state": "running"}
            ]
            fiche.write_text(
                json.dumps(_fiche(channel="beta")), encoding="utf-8"
            )
            marqueur.write_text("stable\n", encoding="utf-8")
            self.assertFalse(
                fabsuite_demarrage._canal_beta_actif(str(env_file), beta_running)
            )
            marqueur.unlink()
            self.assertTrue(
                fabsuite_demarrage._canal_beta_actif(str(env_file), [])
            )
            fiche.write_text(
                json.dumps(_fiche(channel="stable")), encoding="utf-8"
            )
            self.assertFalse(
                fabsuite_demarrage._canal_beta_actif(str(env_file), beta_running)
            )
            fiche.unlink()
            self.assertFalse(
                fabsuite_demarrage._canal_beta_actif(str(env_file), beta_running)
            )
            fiche.write_text(
                json.dumps(_fiche(channel="stable")), encoding="utf-8"
            )
            # Fichier d'environnement de la beta : le marqueur de $HOME reste
            # celui de l'installation active, jamais le dossier beta.
            beta_dir = home / modes.DOSSIER_BETA_NOM
            beta_dir.mkdir()
            beta_env = beta_dir / modes.FICHIER_ENV_BETA
            beta_env.write_text("", encoding="utf-8")
            marqueur.write_text("stable\n", encoding="utf-8")
            self.assertFalse(
                fabsuite_demarrage._canal_beta_actif(str(env_file), beta_running)
            )
            commande_beta = self._commande_beta_status()
            self.assertIn(modes.FICHIER_FICHE_INSTALLATION, commande_beta)
            self.assertIn("fiche_canal", commande_beta)
            actif, canaux = _backend()._simple_channels_info(
                {"beta_containers": 5, "stable_installed": True}
            )
            self.assertEqual(actif, "")
            self.assertFalse(canaux["beta"]["active"])
            self.assertFalse(canaux["stable"]["active"])

    def _commande_beta_status(self):
        backend = _backend()
        commandes = []

        def exec_capture(commande, **kwargs):
            commandes.append(commande)
            return 0, "beta_dir=/tmp/beta\nactive_channel=stable\n"

        backend._exec_remote_capture = exec_capture
        backend.beta_status()
        self.assertTrue(commandes)
        return commandes[0]

    def test_05_adresses_et_sondes_lues_dans_la_fiche(self):
        backend = _backend()
        fiche = _fiche()
        fiche["apps"]["fabtrack"]["health_url"] = (
            "http://127.0.0.1:5556/sante/fabtrack"
        )
        conteneurs = [
            {
                "name": "fabtrack",
                "app": "fabtrack",
                "state": "running",
                "health": "healthy",
            }
        ]
        commandes = []
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande) or (0, "APP|fabtrack|1\n")
        )
        apps = backend._repair_app_health(
            {f"{app['env_prefix']}_PORT": "3001" for app in modes.APPS},
            conteneurs,
            fiche,
        )
        self.assertEqual(apps[0]["ok"], True)
        self.assertTrue(
            any(
                "http://127.0.0.1:5556/sante/fabtrack" in c for c in commandes
            ),
            commandes,
        )
        template = (
            ROOT / "scripts/modeles/fabsuite-ubuntu.sh.in"
        ).read_text(encoding="utf-8")
        debut = template.index("run_audit() {")
        fin = template.index("run_cleanup_safe() {", debut)
        audit = template[debut:fin]
        self.assertIn("_check_host_health_url", audit)
        self.assertIn("@@APP_ID_FABBOARD@@ health_url", audit)

    def test_06_cache_adresse_publique_a_une_peremption(self):
        backend = _backend()
        appels = []

        def exec_capture(commande, **kwargs):
            appels.append(commande)
            return 0, "31.37.43.104\n"

        backend._exec_remote_capture = exec_capture
        horloge = iter([0.0, 10.0, 70.0])
        with mock.patch.object(
            fabsuite_ssh_gui.time, "monotonic", lambda: next(horloge)
        ):
            self.assertEqual(backend._repair_public_ip(), "31.37.43.104")
            self.assertEqual(backend._repair_public_ip(), "31.37.43.104")
            self.assertEqual(len(appels), 1)
            self.assertEqual(backend._repair_public_ip(), "31.37.43.104")
            self.assertEqual(len(appels), 2)
        self.assertLessEqual(
            modes.CACHE_ADRESSE_PUBLIQUE_SECONDES, 60
        )

    def test_07_etat_illisible_n_annonce_pas_une_panne(self):
        rapport = fabsuite_repairs.build_repair_report(
            {
                "env": {},
                "containers": [],
                "apps": [],
                "docker": {
                    "installed": True,
                    "candidates": [],
                    "current": "",
                    "error": "connexion SSH coupee",
                },
                "disk": {},
                "domain": {"configured": False},
                "certificate": {"configured": False},
                "time": {},
                "pronote": {},
                "backup": {},
                "port_conflicts": [],
                "fiche_note": "La fiche a été régénérée.",
            }
        )
        self.assertEqual(rapport["main"]["id"], "docker-unknown")
        self.assertIn("n'a pas pu être lu", rapport["main"]["cause"])
        self.assertNotIn("est arrêté", rapport["main"]["title"])
        self.assertEqual(rapport["fiche_note"], "La fiche a été régénérée.")
        illisible = fabsuite_repairs.build_repair_report(
            {
                "env": {},
                "containers": [],
                "apps": [],
                "docker": {
                    "installed": None,
                    "candidates": [],
                    "current": "",
                    "error": "",
                },
                "disk": {},
                "domain": {"configured": False},
                "certificate": {"configured": False},
                "time": {},
                "pronote": {},
                "backup": {},
                "port_conflicts": [],
                "fiche_note": "",
            }
        )
        self.assertEqual(illisible["main"]["id"], "docker-unknown")
        self.assertNotIn("est arrêté", illisible["main"]["title"])
        health = fabsuite_health_report(containers_error="permission denied")
        controle = next(
            c for c in health["checks"] if c["id"] == "containers"
        )
        self.assertIn("n'a pas pu être lu", controle["cause"])
        self.assertNotIn("est arrêtée", controle["cause"])

    def test_08_env_et_marqueur_du_bon_dossier(self):
        backend = _backend()
        backend.state["remote_dir"] = "/home/fablab/fabsuite-installer"
        chemin_beta = backend._simple_env_path(
            "beta", {"beta_dir": "/home/fablab/autre-beta"}
        )
        self.assertEqual(chemin_beta, "/home/fablab/autre-beta/.env")
        chemin_stable = backend._simple_env_path("stable", {})
        self.assertEqual(
            chemin_stable,
            f"/home/fablab/fabsuite-installer/{modes.FICHIER_ENV}",
        )
        self.assertNotIn(modes.DOSSIER_BETA_NOM, chemin_stable)
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier)
            (home / "fabsuite-installer").mkdir()
            env_file = home / "fabsuite-installer" / modes.FICHIER_ENV
            env_file.write_text("", encoding="utf-8")
            (home / modes.FICHIER_MARQUEUR_CANAL).write_text(
                "stable\n", encoding="utf-8"
            )
            # La fiche beta laissee dans le dossier beta ne change pas le canal
            # actif tant que le marqueur de $HOME designe le stable.
            beta_dir = home / modes.DOSSIER_BETA_NOM
            beta_dir.mkdir()
            (beta_dir / modes.FICHIER_FICHE_INSTALLATION).write_text(
                json.dumps(_fiche(channel="beta")), encoding="utf-8"
            )
            self.assertFalse(
                fabsuite_demarrage._canal_beta_actif(
                    str(env_file),
                    [{"name": "fabhome-beta", "state": "running"}],
                )
            )


def fabsuite_health_report(**kwargs):
    from fabsuite_health import build_health_report

    return build_health_report(
        env_text="",
        containers=[],
        containers_error=kwargs.get("containers_error", ""),
    )


if __name__ == "__main__":
    unittest.main()
