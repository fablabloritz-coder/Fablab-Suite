"""Tests du contrôle de démarrage et du garde-fou des deux moteurs Docker.

Le contrôle doit dire clairement, en français simple, si une ancienne image a
pris la place d'une application (mauvais moteur, port tenu par un conteneur
homonyme, version servie différente du code installé).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_demarrage as demarrage  # noqa: E402
from support_env import BASH  # noqa: E402


def _conteneur(socket, nom, etat="running", ports="", image="img:latest"):
    return {
        "socket": socket,
        "name": nom,
        "state": etat,
        "status": "Up" if etat == "running" else "Exited",
        "ports": ports,
        "image": image,
    }


def _http(version, ok=True, health_ok=True, erreur=""):
    return {
        "ok": ok,
        "version": version,
        "health_ok": health_ok,
        "error": erreur,
        "hote": "127.0.0.1",
    }


SNAP = "unix:///run/snap.docker/docker.sock"
APT = "unix:///var/run/docker.sock"
VERSIONS = {
    "fabhome": "1.53.0",
    "fabtrack": "2.33.0",
    "pretgo": "1.40.0",
    "fabboard": "3.43.0",
    "fabinventory": "2.25.0",
}


class VersionAttendueTest(unittest.TestCase):
    def test_lit_app_version_dans_le_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier = Path(tmp)
            (dossier / "FabHome" / "routes").mkdir(parents=True)
            (dossier / "FabHome" / "routes" / "__init__.py").write_text(
                'from x import y\nAPP_VERSION = "1.53.0"\n', encoding="utf-8"
            )
            self.assertEqual(
                demarrage.version_attendue(str(dossier), "FabHome/routes/__init__.py"),
                "1.53.0",
            )
            self.assertEqual(
                demarrage.version_attendue(str(dossier), "Absent/app.py"), ""
            )

    def test_ports_publies_accepte_les_deux_familles(self):
        self.assertEqual(
            demarrage.ports_publies("0.0.0.0:3001->3000/tcp, [::]:3001->3000/tcp"),
            [3001, 3001],
        )
        self.assertEqual(
            demarrage.ports_publies("127.0.0.1:5680->5580/tcp"),
            [5680],
        )
        self.assertEqual(demarrage.ports_publies(""), [])

    def test_env_et_port(self):
        env = demarrage.parse_env(
            'INSTALL_DIR="$HOME/fablab-suite"\nFABHOME_PORT="3101"\n'
        )
        self.assertEqual(env["INSTALL_DIR"], "$HOME/fablab-suite")
        self.assertEqual(demarrage.port_app(env, "FABHOME_PORT", 3001), 3101)
        self.assertEqual(demarrage.port_app({}, "FABHOME_PORT", 3001), 3001)


class InterrogerAppsTest(unittest.TestCase):
    """La sonde de demarrage ne lit pas les API protegees de FabInventory."""

    def test_fabinventory_lit_le_manifeste_et_sonde_admin_login(self):
        appels = []

        class Reponse:
            status = 200

            def read(self):
                return b'{"version": "1.0.0", "status": "ok"}'

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def faux_urlopen(demande, timeout=4):
            appels.append(getattr(demande, "full_url", str(demande)))
            return Reponse()

        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        with mock.patch.object(demarrage.urllib.request, "urlopen", faux_urlopen):
            resultats = demarrage.interroger_apps(env, timeout=1)

        fab = resultats["fabinventory"]
        self.assertTrue(fab["ok"])
        self.assertTrue(fab["health_ok"])
        self.assertEqual(fab["version"], "1.0.0")
        self.assertTrue(
            any(url.endswith(":5590/api/fabsuite/manifest") for url in appels)
        )
        self.assertTrue(any(url.endswith(":5590/admin/login") for url in appels))
        self.assertFalse(
            any(url.endswith(":5590/api/fabsuite/health") for url in appels)
        )
        for app in ("fabhome", "fabtrack", "pretgo", "fabboard"):
            self.assertTrue(resultats[app]["ok"], app)
            self.assertTrue(resultats[app]["health_ok"], app)

    def test_fabinventory_manifeste_illisible_n_est_pas_ok(self):
        appels = []

        class Reponse:
            status = 200

            def read(self):
                return b'{"version": "1.0.0", "status": "ok"}'

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def faux_urlopen(demande, timeout=4):
            url = getattr(demande, "full_url", str(demande))
            appels.append(url)
            if url.endswith(":5590/api/fabsuite/manifest"):
                raise demarrage.urllib.error.HTTPError(
                    url, 401, "UNAUTHORIZED", {}, None
                )
            return Reponse()

        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        with mock.patch.object(demarrage.urllib.request, "urlopen", faux_urlopen):
            resultats = demarrage.interroger_apps(env, timeout=1)

        fab = resultats["fabinventory"]
        self.assertFalse(fab["ok"])
        self.assertFalse(fab["health_ok"])
        self.assertEqual(fab["version"], "")
        self.assertIn("401", fab["error"])
        self.assertFalse(
            any(url.endswith(":5590/admin/login") for url in appels)
        )


class AnalyseCanalTest(unittest.TestCase):
    def _conteneurs_sains(self, canal="stable"):
        suffixe = "-beta" if canal == "beta" else ""
        ports = {"stable": 0, "beta": 100}
        decalage = ports[canal]
        resultat = []
        for app_id, _label, _cle, defaut, _fichier in demarrage.APPS:
            port = defaut + decalage
            resultat.append(
                _conteneur(
                    SNAP if canal == "beta" else SNAP,
                    f"{app_id}{suffixe}",
                    ports=f"0.0.0.0:{port}->{defaut}/tcp",
                )
            )
        return resultat

    def _http_sains(self):
        return {app: _http(version) for app, version in VERSIONS.items()}

    def _analyser(self, conteneurs=None, http=None, dossier="", canal="stable", env=None):
        env = env or {"DOCKER_HOST": SNAP}
        return demarrage.analyser_canal(
            canal,
            env,
            conteneurs if conteneurs is not None else self._conteneurs_sains(canal),
            http if http is not None else self._http_sains(),
            dossier,
        )

    def test_cinq_apps_bon_moteur_bonne_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier = Path(tmp)
            for app_id, _label, _cle, defaut, _fichier in demarrage.APPS:
                self._ecrire_version(dossier, app_id, VERSIONS[app_id])
            rapport = self._analyser(dossier=str(dossier))
        self.assertEqual(rapport["state"], "ok")
        self.assertTrue(all(a["state"] == "ok" for a in rapport["apps"]))
        self.assertIn("bonne version", rapport["summary"])

    def _ecrire_version(self, dossier, app_id, version):
        for a_id, _label, _cle, _defaut, fichier in demarrage.APPS:
            if a_id == app_id:
                chemin = dossier / fichier
                chemin.parent.mkdir(parents=True, exist_ok=True)
                chemin.write_text(f'APP_VERSION = "{version}"\n', encoding="utf-8")

    def test_ancienne_image_homonyme_sur_autre_moteur(self):
        conteneurs = self._conteneurs_sains()
        # Le vieux conteneur apt porte le meme nom et publie le port 5580.
        conteneurs.append(
            _conteneur(APT, "fabboard", ports="0.0.0.0:5580->5580/tcp", image="fabboard:old")
        )
        http = self._http_sains()
        http["fabboard"] = _http("3.6.0")
        with tempfile.TemporaryDirectory() as tmp:
            for app_id, version in VERSIONS.items():
                self._ecrire_version(Path(tmp), app_id, version)
            rapport = self._analyser(
                conteneurs=conteneurs, http=http, dossier=tmp
            )
        self.assertEqual(rapport["state"], "blocked")
        app = next(a for a in rapport["apps"] if a["app"] == "fabboard")
        self.assertEqual(app["state"], "blocked")
        self.assertIn("ancienne image a pris la place", app["cause"])
        self.assertIn("3.6.0", app["detail"])
        self.assertIn("3.43.0", app["detail"])
        self.assertIn(APT, app["cause"])

    def test_version_servie_differente_du_code_installe(self):
        http = self._http_sains()
        http["fabhome"] = _http("1.45.5")
        with tempfile.TemporaryDirectory() as tmp:
            for app_id, version in VERSIONS.items():
                self._ecrire_version(Path(tmp), app_id, version)
            rapport = self._analyser(http=http, dossier=tmp)
        self.assertEqual(rapport["state"], "blocked")
        app = next(a for a in rapport["apps"] if a["app"] == "fabhome")
        self.assertIn("ancienne image a pris la place", app["cause"])
        self.assertIn("1.45.5", app["cause"])
        self.assertIn("1.53.0", app["cause"])

    def test_port_tenu_par_un_conteneur_etranger(self):
        conteneurs = self._conteneurs_sains()
        conteneurs.append(
            _conteneur(SNAP, "frigoscan", ports="0.0.0.0:3001->8000/tcp")
        )
        with tempfile.TemporaryDirectory() as tmp:
            for app_id, version in VERSIONS.items():
                self._ecrire_version(Path(tmp), app_id, version)
            rapport = self._analyser(conteneurs=conteneurs, dossier=tmp)
        self.assertEqual(rapport["state"], "blocked")
        app = next(a for a in rapport["apps"] if a["app"] == "fabhome")
        self.assertIn("frigoscan", app["cause"])
        self.assertIn("3001", app["cause"])

    def test_conteneur_stopped_sur_autre_moteur_est_une_attention(self):
        conteneurs = self._conteneurs_sains() + [
            _conteneur(APT, "fabtrack", etat="exited")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for app_id, version in VERSIONS.items():
                self._ecrire_version(Path(tmp), app_id, version)
            rapport = self._analyser(conteneurs=conteneurs, dossier=tmp)
        self.assertEqual(rapport["state"], "attention")
        app = next(a for a in rapport["apps"] if a["app"] == "fabtrack")
        self.assertEqual(app["state"], "attention")
        self.assertIn("prochain redémarrage", app["cause"])

    def test_app_absente_ou_port_muet(self):
        conteneurs = [
            c for c in self._conteneurs_sains() if c["name"] != "pretgo"
        ]
        http = self._http_sains()
        http["pretgo"] = _http("", ok=False, erreur="connexion refusée")
        rapport = self._analyser(conteneurs=conteneurs, http=http)
        self.assertEqual(rapport["state"], "blocked")
        app = next(a for a in rapport["apps"] if a["app"] == "pretgo")
        self.assertIn("absent", app["cause"])

    def test_beta_utilise_les_noms_et_ports_beta(self):
        env = {
            "DOCKER_HOST": SNAP,
            "FABHOME_PORT": "3101",
            "FABTRACK_PORT": "5655",
            "PRETGO_PORT": "5100",
            "FABBOARD_PORT": "5680",
            "FABINVENTORY_PORT": "5690",
        }
        conteneurs = self._conteneurs_sains("beta")
        with tempfile.TemporaryDirectory() as tmp:
            for app_id, version in VERSIONS.items():
                self._ecrire_version(Path(tmp), app_id, version)
            rapport = self._analyser(
                conteneurs=conteneurs,
                http=self._http_sains(),
                canal="beta",
                env=env,
                dossier=tmp,
            )
        self.assertEqual(rapport["state"], "ok")
        self.assertTrue(all(a["port"] != 3001 for a in rapport["apps"]))
        self.assertIn("bêta", rapport["summary"])

    def test_rapport_complet_et_sortie_francaise(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "fabsuite-ubuntu.env"
            env_file.write_text(f"DOCKER_HOST={APT}\n", encoding="utf-8")
            rapport = demarrage.rapport_complet(str(env_file))
        self.assertIn("channels", rapport)
        self.assertEqual(rapport["channels"][0]["name"], "stable")
        texte = demarrage.texte_francais(rapport)
        self.assertIn("Démarrage", texte)
        self.assertIn("FabBoard", texte)

    def _rapport_deux_canaux(self, marqueur, conteneurs=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code_dir = root / "fablab-suite"
            for app_id, version in VERSIONS.items():
                self._ecrire_version(code_dir, app_id, version)
            installer = root / "fabsuite-installer"
            installer.mkdir()
            env_file = installer / "fabsuite-ubuntu.env"
            env_file.write_text(
                f"DOCKER_HOST={SNAP}\nINSTALL_DIR={code_dir}\n",
                encoding="utf-8",
            )
            (root / "fabsuite-active-channel").write_text(
                marqueur + "\n", encoding="utf-8"
            )
            beta_dir = root / "fablab-suite-beta"
            beta_dir.mkdir()
            beta_env = beta_dir / ".env"
            beta_env.write_text(f"DOCKER_HOST={SNAP}\n", encoding="utf-8")
            if conteneurs is None:
                conteneurs = self._conteneurs_sains("stable")
            with mock.patch.object(
                demarrage, "collecter_conteneurs", return_value=conteneurs
            ), mock.patch.object(
                demarrage, "interroger_apps", return_value=self._http_sains()
            ):
                return demarrage.rapport_complet(str(env_file), str(beta_env))

    def test_beta_dormante_ignoree_quand_le_canal_actif_est_stable(self):
        rapport = self._rapport_deux_canaux("stable")
        self.assertEqual(
            [canal["name"] for canal in rapport["channels"]], ["stable"]
        )
        self.assertEqual(rapport["state"], "ok")

    def test_beta_active_controlee_quand_le_marqueur_dit_beta(self):
        rapport = self._rapport_deux_canaux("beta")
        self.assertEqual(
            [canal["name"] for canal in rapport["channels"]], ["beta"]
        )

    def test_conteneur_beta_ne_prime_pas_sur_le_marqueur_stable(self):
        conteneurs = self._conteneurs_sains("stable") + [
            _conteneur(SNAP, "fabinventory-beta", ports="0.0.0.0:5690->5590/tcp")
        ]
        rapport = self._rapport_deux_canaux("stable", conteneurs)
        self.assertEqual(
            [canal["name"] for canal in rapport["channels"]], ["stable"]
        )

    def test_conteneur_beta_arrete_ne_rend_pas_la_beta_active(self):
        conteneurs = self._conteneurs_sains("stable") + [
            _conteneur(SNAP, "fabinventory-beta", etat="exited")
        ]
        rapport = self._rapport_deux_canaux("stable", conteneurs)
        self.assertEqual(
            [canal["name"] for canal in rapport["channels"]], ["stable"]
        )
        self.assertEqual(rapport["state"], "ok")


class GardeFouScriptsTest(unittest.TestCase):
    def test_helper_stable_nettoie_et_verifie_les_ports(self):
        texte = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        for attendu in (
            "NOMS_CONTENEURS_SUITE",
            "nettoyer_homonymes_autres_moteurs",
            "conteneurs_public_port",
            "sockets_docker_autres",
            "une ancienne image",
            '_check_host_health_url "FabInventory" "$audit_fabinventory_health"',
            '_check_host_health "FabInventory" "$audit_fabinventory_url_host" "/admin/login"',
        ):
            self.assertIn(attendu, texte)
        for fonction in ("run_install", "run_update", "run_start", "run_restart"):
            bloc = texte.split(f"{fonction}()", 1)[1].split("\n}\n", 1)[0]
            self.assertIn("nettoyer_homonymes_autres_moteurs", bloc, fonction)
        # Le port tenu par l'autre moteur est refuse avant tout demarrage.
        bloc = texte.split("check_port_free()", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("conteneurs_public_port", bloc)
        self.assertIn("l'autre moteur", bloc)

    def test_beta_nettoie_et_refuse_un_port_etranger(self):
        texte = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        for attendu in (
            "NOMS_CONTENEURS_BETA",
            "nettoyer_homonymes_autres_moteurs",
            "verifier_ports_beta",
            "cmd_start()",
            "  start) cmd_start ;;",
        ):
            self.assertIn(attendu, texte)
        install = texte.split("cmd_install()", 1)[1].split("cmd_start()", 1)[0]
        self.assertIn("nettoyer_homonymes_autres_moteurs", install)
        self.assertIn("verifier_ports_beta", install)
        self.assertIn("restart: always", " ".join(
            (ROOT / app / "docker-compose.beta.yml").read_text(encoding="utf-8")
            for app in ("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")
        ))

    def test_bash_syntaxe_des_deux_scripts(self):
        for script in ("fabsuite-ubuntu.sh", "fabsuite_beta.sh"):
            resultat = subprocess.run(
                [BASH, "-n", str(ROOT / script)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_aide_et_parseur_du_helper(self):
        resultat = subprocess.run(
            [BASH, str(ROOT / "fabsuite-ubuntu.sh"), "--help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("HELPER_VERSION", (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8"))


class SanteDemarrageTest(unittest.TestCase):
    def test_etat_ok_et_etat_bloque_dans_le_journal_de_sante(self):
        import fabsuite_health as health

        ok = {
            "state": "ok",
            "summary": "Les cinq applications répondent avec la bonne version.",
            "channels": [],
        }
        controle = health._check_demarrage(ok)
        self.assertEqual(controle["state"], "ok")
        self.assertIn("bonne version", controle["detail"])

        bloque = {
            "state": "blocked",
            "summary": "Une ancienne image a pris la place de FabBoard.",
            "channels": [
                {
                    "name": "beta",
                    "apps": [
                        {
                            "label": "FabBoard",
                            "state": "blocked",
                            "cause": "Une ancienne image a pris la place de FabBoard.",
                            "detail": "Version servie : 3.6.0 ; version attendue : 3.43.0.",
                        }
                    ],
                }
            ],
        }
        controle = health._check_demarrage(bloque)
        self.assertEqual(controle["state"], "blocked")
        self.assertIn("ancienne image", controle["cause"])
        self.assertIn("3.6.0", controle["detail"])
        self.assertTrue(controle["buttons"])
        self.assertIn("Installer la suite", controle["action"])

    def test_controle_absent_ajoute_pas_de_ligne(self):
        import fabsuite_health as health

        self.assertIsNone(health._check_demarrage(None))
        controle = health._check_demarrage(None, "module absent")
        self.assertEqual(controle["state"], "attention")
        self.assertIn("module absent", controle["cause"])

    def test_rapport_complet_integre_le_controle(self):
        import fabsuite_health as health

        rapport = health.build_health_report(
            env_text="",
            containers=[],
            demarrage={
                "state": "ok",
                "summary": "Les cinq applications répondent avec la bonne version.",
                "channels": [],
            },
        )
        self.assertTrue(any(c["id"] == "demarrage" for c in rapport["checks"]))


class LectureConteneursEncodageTest(unittest.TestCase):
    def test_lire_conteneurs_decode_cp1252_et_cp850(self):
        for encodage, nom in (("cp1252", "Série"), ("cp850", "activé")):
            ligne = json.dumps(
                {"Names": nom, "State": "running", "Status": "Up"},
                ensure_ascii=False,
            )
            sortie = ligne.encode(encodage)
            resultat = subprocess.CompletedProcess(
                [], 0, stdout=sortie, stderr=b""
            )
            with mock.patch.object(
                demarrage.subprocess, "run", return_value=resultat
            ) as run:
                conteneurs = demarrage._lire_conteneurs("unix:///x.sock", 5)
            self.assertEqual(len(conteneurs), 1)
            self.assertEqual(conteneurs[0]["name"], nom)
            self.assertNotIn("text", run.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
