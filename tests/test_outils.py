"""Tests du module des outils de diagnostic lus dans la fiche d'etat."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import fabsuite_fiche as fiche  # noqa: E402
import fabsuite_outils as outils  # noqa: E402

SNAP = "unix:///run/snap.docker/docker.sock"


def _outil(identifiant, label, conteneurs, port, **extra):
    valeur = {
        "id": identifiant,
        "label": label,
        "containers": conteneurs,
        "port": port,
        "local_url": f"http://127.0.0.1:{port}" if port else "",
        "health_url": f"http://127.0.0.1:{port}/_health/" if port else "",
        "health_kind": "http" if port else "container",
    }
    valeur.update(extra)
    return valeur


def _fiche(outils=None, dossier="/opt/fablab-suite"):
    if outils is None:
        outils = [
            _outil(
                "glitchtip",
                "GlitchTip",
                ["glitchtip-web", "glitchtip-worker", "glitchtip-postgres", "glitchtip-redis"],
                5800,
                log_container="glitchtip-web",
                backup={
                    "kind": "pg_dump",
                    "container": "glitchtip-postgres",
                    "database": "glitchtip",
                    "user": "glitchtip",
                    "dir": "/home/steven/glitchtip/backups",
                },
                reinitialisation={
                    "kind": "django",
                    "container": "glitchtip-web",
                    "account": "admin@example.org",
                    "file": "/home/steven/glitchtip/identifiants-admin.txt",
                },
            ),
            _outil(
                "dozzle",
                "Dozzle",
                ["dozzle"],
                5801,
                health_url="http://127.0.0.1:5801/healthcheck",
                logs_viewer=True,
            ),
            _outil(
                "diun",
                "Diun",
                ["diun"],
                None,
                health_url="",
                health_kind="container",
            ),
        ]
    return fiche.construire_fiche(
        {"DOCKER_HOST": SNAP}, dossier, "stable", outils=outils
    )


def _conteneurs(noms, etat="running", statut="Up 2 hours (healthy)", image="image:1.2.3"):
    return {
        nom.lower(): {"name": nom, "state": etat, "status": statut, "image": image}
        for nom in noms
    }


def _ecrire(fiche_dict, dossier):
    chemin = Path(dossier) / "fabsuite-install-state.json"
    fiche.ecrire_fiche(fiche_dict, str(chemin))
    return str(chemin)


class StatutOutilsTest(unittest.TestCase):
    def test_outil_absent_de_la_fiche_absent_du_rapport(self):
        une_fiche = _fiche(outils=[_outil("dozzle", "Dozzle", ["dozzle"], 5801)])
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["dozzle"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin)
        self.assertTrue(rapport["ok"])
        self.assertEqual([o["id"] for o in rapport["tools"]], ["dozzle"])

    def test_fiche_absente_dit_etat_inconnu_et_propose_regenerer(self):
        with tempfile.TemporaryDirectory() as tmp:
            rapport = outils.statut(str(Path(tmp) / "absente.json"))
        self.assertFalse(rapport["ok"])
        self.assertTrue(rapport["unknown"])
        self.assertEqual(rapport["tools"], [])
        self.assertIn("État inconnu", rapport["error"])
        self.assertIn("Rafraîchir", rapport["action"])

    def test_sonde_injoignable_donne_etat_inconnu_pas_arrete(self):
        une_fiche = _fiche(
            outils=[
                _outil(
                    "glitchtip",
                    "GlitchTip",
                    ["glitchtip-web"],
                    5800,
                    health_url="http://127.0.0.1:5800/_health/",
                )
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["glitchtip-web"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(False, "URLError")
            ):
                rapport = outils.statut(chemin)
        outil = rapport["tools"][0]
        self.assertEqual(outil["state"], "unknown")
        self.assertNotEqual(outil["state"], "stopped")
        self.assertEqual(outil["state_label"], "état inconnu")
        self.assertIn("sonde injoignable", outil["detail"])

    def test_healthchecks_present_absent_et_injoignable(self):
        healthchecks = _outil(
            "healthchecks",
            "Healthchecks",
            ["healthchecks"],
            5803,
            health_url="http://127.0.0.1:5803/health",
            log_container="healthchecks",
        )
        dozzle = _outil(
            "dozzle", "Dozzle", ["dozzle"], 5801, logs_viewer=True
        )
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(_fiche(outils=[dozzle, healthchecks]), tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["dozzle", "healthchecks"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin)
        par_id = {o["id"]: o for o in rapport["tools"]}
        self.assertEqual(list(par_id), ["dozzle", "healthchecks"])
        outil = par_id["healthchecks"]
        self.assertEqual(outil["state"], "running")
        self.assertEqual(outil["label"], "Healthchecks")
        self.assertTrue(outil["can_open"])
        self.assertTrue(outil["can_logs"])
        self.assertTrue(outil["can_restart"])
        self.assertFalse(outil["can_backup"])
        self.assertFalse(outil["can_reset_password"])
        self.assertNotIn("scrutiny", par_id)

        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(_fiche(outils=[healthchecks]), tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["healthchecks"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(False, "URLError")
            ):
                rapport = outils.statut(chemin)
        self.assertEqual(rapport["tools"][0]["state"], "unknown")
        self.assertEqual(rapport["tools"][0]["state_label"], "état inconnu")
        self.assertIn("sonde injoignable", rapport["tools"][0]["detail"])

    def test_description_presente_absente_et_outil_inconnu(self):
        descriptions = {
            "dozzle": "Affiche les journaux des conteneurs, sans terminal.",
            "healthchecks": "Surveille les taches prevues : sauvegardes et reboot.",
        }
        une_fiche = _fiche(
            outils=[
                _outil(
                    "dozzle", "Dozzle", ["dozzle"], 5801,
                    logs_viewer=True, description=descriptions["dozzle"],
                ),
                _outil(
                    "healthchecks", "Healthchecks", ["healthchecks"], 5803,
                    description="  " + descriptions["healthchecks"] + "  ",
                ),
                _outil("beszel", "Beszel", ["beszel"], 5802),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["dozzle", "healthchecks", "beszel"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin)
        par_id = {o["id"]: o for o in rapport["tools"]}
        self.assertEqual(par_id["dozzle"]["description"], descriptions["dozzle"])
        self.assertEqual(par_id["healthchecks"]["description"], descriptions["healthchecks"])
        self.assertEqual(par_id["beszel"]["description"], "")

        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "inconnue.json"
            brute = _fiche()
            brute["outils"] = [
                _outil(
                    "outil_inconnu", "Outil inconnu", ["outil_inconnu"], 5804,
                    description="Surveille un service maison.",
                )
            ]
            chemin.write_text(json.dumps(brute), encoding="utf-8")
            rapport = outils.statut(str(chemin))
        self.assertFalse(rapport["ok"])
        self.assertTrue(rapport["unknown"])
        self.assertIn("État inconnu", rapport["error"])
        self.assertIn("inconnu", rapport["error"])

    def test_scrutiny_absent_et_injoignable_dans_le_schema(self):
        scrutiny = _outil(
            "scrutiny",
            "Scrutiny",
            ["scrutiny"],
            5804,
            health_url="http://127.0.0.1:5804/health",
            log_container="scrutiny",
        )
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(_fiche(outils=[scrutiny]), tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["scrutiny"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(False, "URLError")
            ):
                rapport = outils.statut(chemin)
        self.assertEqual([o["id"] for o in rapport["tools"]], ["scrutiny"])
        self.assertEqual(rapport["tools"][0]["state"], "unknown")
        self.assertNotIn("healthchecks", [o["id"] for o in rapport["tools"]])

    def test_moteur_docker_injoignable_donne_etat_inconnu(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(_fiche(), tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=({}, "moteur Docker injoignable : refus"),
            ):
                rapport = outils.statut(chemin)
        self.assertTrue(rapport["ok"])
        for outil in rapport["tools"]:
            self.assertEqual(outil["state"], "unknown")
            self.assertIn("État inconnu", outil["detail"])

    def test_conteneur_arrete_donne_arrete(self):
        une_fiche = _fiche(outils=[_outil("dozzle", "Dozzle", ["dozzle"], 5801)])
        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(
                    _conteneurs(["dozzle"], etat="exited", statut="Exited (0)"),
                    "",
                ),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}):
                rapport = outils.statut(chemin)
        outil = rapport["tools"][0]
        self.assertEqual(outil["state"], "stopped")
        self.assertEqual(outil["state_label"], "arrêté")

    def test_la_sonde_est_exactement_celle_de_la_fiche(self):
        sonde_fiche = "http://127.0.0.1:5800/sonde-perso/exacte"
        une_fiche = _fiche(
            outils=[
                _outil(
                    "glitchtip",
                    "GlitchTip",
                    ["glitchtip-web"],
                    5800,
                    health_url=sonde_fiche,
                )
            ]
        )
        vues = []

        class Reponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def faux_urlopen(requete, timeout=4):
            vues.append(requete.full_url if hasattr(requete, "full_url") else str(requete))
            return Reponse()

        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["glitchtip-web"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils.urllib.request, "urlopen", faux_urlopen
            ):
                rapport = outils.statut(chemin)
        self.assertEqual(vues, [sonde_fiche])
        self.assertEqual(rapport["tools"][0]["state"], "running")


class ActionsOutilsTest(unittest.TestCase):
    def test_redemarrer_n_appelle_que_les_conteneurs_de_la_fiche(self):
        conteneurs = ["glitchtip-web", "glitchtip-worker", "glitchtip-postgres", "glitchtip-redis"]
        une_fiche = _fiche(
            outils=[_outil("glitchtip", "GlitchTip", conteneurs, 5800)]
        )
        appels = []

        class Resultat:
            returncode = 0
            stdout = "ok"
            stderr = ""

        def faux_docker(moteur, arguments, **kwargs):
            appels.append((moteur, list(arguments)))
            return Resultat()

        with tempfile.TemporaryDirectory() as tmp:
            chemin = _ecrire(une_fiche, tmp)
            with mock.patch.object(outils, "_commande_docker", faux_docker):
                refuse = outils.redemarrer(chemin, "inconnu")
            self.assertFalse(refuse["ok"])
            self.assertEqual(appels, [])
            with mock.patch.object(outils, "_commande_docker", faux_docker):
                rapport = outils.redemarrer(chemin, "glitchtip")
        self.assertTrue(rapport["ok"])
        noms_appeles = [arguments[1] for _moteur, arguments in appels]
        self.assertEqual(set(noms_appeles), set(conteneurs))
        self.assertTrue(set(noms_appeles) <= set(conteneurs))
        self.assertTrue(all(arguments[0] == "restart" for _moteur, arguments in appels))

    def test_sauvegarde_utilise_la_configuration_de_la_fiche_sans_mot_de_passe(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier_backup = Path(tmp) / "backups"
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web", "glitchtip-postgres"],
                        5800,
                        backup={
                            "kind": "pg_dump",
                            "container": "glitchtip-postgres",
                            "database": "glitchtip",
                            "user": "glitchtip",
                            "dir": str(dossier_backup),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)
            commandes = []

            def faux_run(commande, **kwargs):
                commandes.append((list(commande), kwargs))
                flux = kwargs.get("stdout")
                if flux is not None:
                    flux.write(b"-- dump sql\n")

                class Resultat:
                    returncode = 0
                    stderr = b""

                return Resultat()

            with mock.patch.object(outils.subprocess, "run", faux_run):
                rapport = outils.sauvegarder(chemin, "glitchtip")
            self.assertTrue(rapport["ok"], rapport)
            self.assertTrue(Path(rapport["file"]).is_file())
            self.assertEqual(Path(rapport["file"]).read_bytes(), b"-- dump sql\n")
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(os.stat(rapport["file"]).st_mode), 0o600)
        commande, _kwargs = commandes[0]
        self.assertIn("glitchtip-postgres", commande)
        self.assertIn("pg_dump", commande)
        self.assertIn("glitchtip", commande)
        self.assertNotIn("POSTGRES_PASSWORD", " ".join(commande))

    def test_sauvegarde_rotationne_les_sept_derniers_dumps_sql(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier_backup = Path(tmp) / "backups"
            dossier_backup.mkdir()
            for index in range(8):
                ancien = dossier_backup / f"glitchtip-2026010{index + 1}-000000.sql"
                ancien.write_bytes(b"ancien dump\n")
                os.utime(ancien, (1700000000 + index, 1700000000 + index))
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web", "glitchtip-postgres"],
                        5800,
                        backup={
                            "kind": "pg_dump",
                            "container": "glitchtip-postgres",
                            "database": "glitchtip",
                            "user": "glitchtip",
                            "dir": str(dossier_backup),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)

            def faux_run(commande, **kwargs):
                flux = kwargs.get("stdout")
                if flux is not None:
                    flux.write(b"-- dump sql recent\n")

                class Resultat:
                    returncode = 0
                    stderr = b""

                return Resultat()

            with mock.patch.object(outils.subprocess, "run", faux_run):
                rapport = outils.sauvegarder(chemin, "glitchtip")
            self.assertTrue(rapport["ok"], rapport)
            dumps = sorted(dossier_backup.glob("glitchtip-*.sql"))
            self.assertEqual(len(dumps), 7)
            self.assertTrue(Path(rapport["file"]).is_file())
            self.assertFalse((dossier_backup / "glitchtip-20260101-000000.sql").exists())
            self.assertFalse((dossier_backup / "glitchtip-20260102-000000.sql").exists())
            # Le fichier temporaire de sauvegarde ne reste pas dans le dossier.
            self.assertEqual(list(dossier_backup.glob(".sauvegarde-*")), [])

    def test_reinitialisation_ecrit_le_fichier_600_sans_afficher_le_mot_de_passe(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web"],
                        5800,
                        reinitialisation={
                            "kind": "django",
                            "container": "glitchtip-web",
                            "account": "admin@example.org",
                            "file": str(cible),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)
            vus = {}

            def faux_run(commande, **kwargs):
                vus["commande"] = list(commande)
                brut = kwargs.get("input") or ""
                vus["input"] = brut.decode("utf-8") if isinstance(brut, bytes) else brut

                class Resultat:
                    returncode = 0
                    stdout = "RESET_OK\n"
                    stderr = ""

                return Resultat()

            registre = Path(tmp) / "outils-entretien.json"
            with mock.patch.object(outils.subprocess, "run", faux_run):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "glitchtip", str(registre)
                )
            contenu = cible.read_text(encoding="utf-8")
            mode_fichier = (
                stat.S_IMODE(os.stat(cible).st_mode) if os.name != "nt" else 0o600
            )
        self.assertTrue(rapport["ok"], rapport)
        self.assertEqual(rapport["file"], str(cible))
        self.assertEqual(rapport["mode"], "600")
        self.assertIn("Mot de passe : ", contenu)
        mot_de_passe = contenu.split("Mot de passe : ", 1)[1].splitlines()[0]
        self.assertGreaterEqual(len(mot_de_passe), 20)
        self.assertNotIn(mot_de_passe, json.dumps(rapport, ensure_ascii=False))
        # Le script contenant le mot de passe passe par stdin, jamais par argv.
        self.assertIn(mot_de_passe, vus["input"])
        self.assertTrue(all(mot_de_passe not in argument for argument in vus["commande"]))
        self.assertIn("glitchtip-web", vus["commande"])
        self.assertIn("-w", vus["commande"])
        self.assertIn("/code", vus["commande"])
        self.assertIn(json.dumps("admin@example.org"), vus["input"])
        self.assertIn("check_password(mdp)", vus["input"])
        self.assertEqual(mode_fichier, 0o600)

    def test_reinitialisation_refusee_hors_fiche_et_sans_fichier(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web"],
                        5800,
                        reinitialisation={
                            "kind": "django",
                            "container": "glitchtip-web",
                            "account": "admin@example.org",
                            "file": str(cible),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)
            appels = []
            with mock.patch.object(
                outils.subprocess,
                "run",
                lambda *a, **k: appels.append((a, k)),
            ):
                absent = outils.reinitialiser_mot_de_passe(
                    chemin, "inconnu", str(Path(tmp) / "outils-entretien.json")
                )
            self.assertFalse(absent["ok"])
            self.assertEqual(appels, [])
            self.assertFalse(cible.exists())


class ReinitialisationOutilsTest(unittest.TestCase):
    HASH_ANCIEN = "$2a$11$" + "a" * 53
    HASH_NOUVEAU = "$2a$11$" + "b" * 53

    def _registre_avec(
        self,
        dossier,
        outil_id,
        identifiant,
        mot_de_passe,
        url,
        note="",
    ):
        registre = Path(dossier) / "outils-entretien.json"
        outils.ecrire_comptes(
            str(registre),
            {
                "outils": {
                    outil_id: {
                        "url": url,
                        "identifiant": identifiant,
                        "mot_de_passe": mot_de_passe,
                        "cree_le": "2026-12-27T12:00:00+00:00",
                        "note": note,
                    }
                }
            },
        )
        return registre

    @staticmethod
    def _mode(chemin):
        return stat.S_IMODE(os.stat(chemin).st_mode) if os.name != "nt" else 0o600

    def test_django_healthchecks_conserve_les_autres_lignes_et_son_dossier(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            cible.write_text(
                "Healthchecks - http://192.168.1.65:5803\n"
                "Compte : s.lefrancois54@gmail.com\n"
                "Mot de passe  : ancien-mdp-healthchecks\n"
                "Notifications ntfy (sans compte) : https://ntfy.sh/exemple\n",
                encoding="utf-8",
            )
            registre = self._registre_avec(
                tmp,
                "healthchecks",
                "s.lefrancois54@gmail.com",
                "ancien-mdp-healthchecks",
                "http://192.168.1.65:5803",
                note="Compte admin",
            )
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "healthchecks",
                        "Healthchecks",
                        ["healthchecks"],
                        5803,
                        health_url="http://127.0.0.1:5803/health",
                        log_container="healthchecks",
                        reinitialisation={
                            "kind": "django",
                            "container": "healthchecks",
                            "account": "s.lefrancois54@gmail.com",
                            "file": str(cible),
                            "workdir": "/opt/healthchecks",
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)
            vus = {}

            def faux_run(commande, **kwargs):
                vus["commande"] = list(commande)
                brut = kwargs.get("input") or ""
                vus["input"] = brut.decode("utf-8") if isinstance(brut, bytes) else brut

                class Resultat:
                    returncode = 0
                    stdout = "RESET_OK\n"
                    stderr = ""

                return Resultat()

            with mock.patch.object(outils.subprocess, "run", faux_run):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "healthchecks", str(registre)
                )
            contenu = cible.read_text(encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(registre))
            mode = self._mode(cible)
        self.assertTrue(rapport["ok"], rapport)
        self.assertNotIn("ancien-mdp-healthchecks", contenu)
        self.assertIn(
            "Notifications ntfy (sans compte) : https://ntfy.sh/exemple", contenu
        )
        self.assertIn("Compte : s.lefrancois54@gmail.com", contenu)
        self.assertIn("Mot de passe  : ", contenu)
        mdp = contenu.split("Mot de passe  : ", 1)[1].splitlines()[0]
        self.assertGreaterEqual(len(mdp), 20)
        self.assertNotIn(mdp, json.dumps(rapport, ensure_ascii=False))
        self.assertTrue(all(mdp not in argument for argument in vus["commande"]))
        self.assertIn(mdp, vus["input"])
        self.assertIn("check_password(mdp)", vus["input"])
        self.assertIn("-w", vus["commande"])
        self.assertIn("/opt/healthchecks", vus["commande"])
        self.assertEqual(vus["commande"][vus["commande"].index("python") + 1], "manage.py")
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["healthchecks"]["mot_de_passe"], mdp)
        self.assertEqual(
            lu["outils"]["healthchecks"]["url"], "http://192.168.1.65:5803"
        )
        self.assertEqual(
            lu["outils"]["healthchecks"]["cree_le"],
            "2026-12-27T12:00:00+00:00",
        )
        self.assertEqual(lu["outils"]["healthchecks"]["note"], "Compte admin")
        self.assertEqual(mode, 0o600)

    def test_echec_outil_restaure_fichier_et_registre(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            ancien_contenu = (
                "Healthchecks - http://192.168.1.65:5803\n"
                "Compte : s.lefrancois54@gmail.com\n"
                "Mot de passe  : ancien-mdp-healthchecks\n"
            )
            cible.write_text(ancien_contenu, encoding="utf-8")
            registre = self._registre_avec(
                tmp,
                "healthchecks",
                "s.lefrancois54@gmail.com",
                "ancien-mdp-healthchecks",
                "http://192.168.1.65:5803",
            )
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "healthchecks",
                        "Healthchecks",
                        ["healthchecks"],
                        5803,
                        health_url="http://127.0.0.1:5803/health",
                        reinitialisation={
                            "kind": "django",
                            "container": "healthchecks",
                            "account": "s.lefrancois54@gmail.com",
                            "file": str(cible),
                            "workdir": "/opt/healthchecks",
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)

            class Echec:
                returncode = 1
                stdout = ""
                stderr = ""

            with mock.patch.object(outils.subprocess, "run", return_value=Echec()):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "healthchecks", str(registre)
                )
            contenu_apres = cible.read_text(encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(registre))
        self.assertFalse(rapport["ok"])
        self.assertTrue(rapport["action"])
        self.assertEqual(contenu_apres, ancien_contenu)
        self.assertEqual(erreur, "")
        self.assertEqual(
            lu["outils"]["healthchecks"]["mot_de_passe"],
            "ancien-mdp-healthchecks",
        )

    def _fiche_bcrypt(self, tmp, cible, users_file, compte="dozzle_efae43"):
        une_fiche = _fiche(
            outils=[
                _outil(
                    "dozzle",
                    "Dozzle",
                    ["dozzle"],
                    5801,
                    health_url="http://127.0.0.1:5801/healthcheck",
                    reinitialisation={
                        "kind": "bcrypt_yaml",
                        "container": "dozzle",
                        "account": compte,
                        "file": str(cible),
                        "users_file": str(users_file),
                        "login_path": "/api/token",
                    },
                )
            ]
        )
        return _ecrire(une_fiche, tmp)

    @staticmethod
    def _yaml_comptes(hash_mdp):
        return (
            "users:\n"
            "    dozzle_efae43:\n"
            '        email: ""\n'
            "        name: Steven\n"
            f'        password: "{hash_mdp}"\n'
            '        github: ""\n'
            '        filter: ""\n'
            "        roles: none\n"
        )

    def test_bcrypt_yaml_change_le_hash_sans_redemarrer_si_la_connexion_marche(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.yml"
            users.write_text(self._yaml_comptes(self.HASH_ANCIEN), encoding="utf-8")
            cible = Path(tmp) / "identifiants.txt"
            cible.write_text(
                "Dozzle - http://192.168.1.65:5801\n"
                "Utilisateur : dozzle_efae43\n"
                "Mot de passe  : ancien-mdp-dozzle\n",
                encoding="utf-8",
            )
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "ancien-mdp-dozzle",
                "http://192.168.1.65:5801",
            )
            chemin = self._fiche_bcrypt(tmp, cible, users)
            verifications = []
            docker_appels = []

            def faux_verif(url, compte, mdp):
                verifications.append((url, compte, mdp))
                return True

            def faux_docker(moteur, arguments, **kwargs):
                docker_appels.append(list(arguments))

                class Resultat:
                    returncode = 0
                    stdout = ""
                    stderr = ""

                return Resultat()

            with mock.patch.object(
                outils, "_hash_bcrypt", return_value=self.HASH_NOUVEAU
            ), mock.patch.object(
                outils, "_verifier_connexion_formulaire", faux_verif
            ), mock.patch.object(outils, "_commande_docker", faux_docker):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "dozzle", str(registre)
                )
            users_apres = users.read_text(encoding="utf-8")
            cible_apres = cible.read_text(encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(registre))
            mode_users = self._mode(users)
            mode_cible = self._mode(cible)
        self.assertTrue(rapport["ok"], rapport)
        self.assertEqual(docker_appels, [])
        self.assertEqual(rapport["restarted"], [])
        self.assertNotIn("redémarré", rapport["message"])
        self.assertIn(self.HASH_NOUVEAU, users_apres)
        self.assertNotIn(self.HASH_ANCIEN, users_apres)
        self.assertIn("name: Steven", users_apres)
        self.assertIn("roles: none", users_apres)
        self.assertIn("Utilisateur : dozzle_efae43", cible_apres)
        self.assertIn("Mot de passe  : ", cible_apres)
        mdp = cible_apres.split("Mot de passe  : ", 1)[1].splitlines()[0]
        self.assertNotIn(mdp, json.dumps(rapport, ensure_ascii=False))
        self.assertEqual(verifications[0][0], "http://127.0.0.1:5801/api/token")
        self.assertEqual(verifications[0][1], "dozzle_efae43")
        self.assertEqual(verifications[0][2], mdp)
        self.assertTrue(all(mdp not in argument for argument in docker_appels))
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["dozzle"]["mot_de_passe"], mdp)
        self.assertEqual(
            lu["outils"]["dozzle"]["url"], "http://192.168.1.65:5801"
        )
        self.assertEqual(
            lu["outils"]["dozzle"]["cree_le"],
            "2026-12-27T12:00:00+00:00",
        )
        self.assertEqual(mode_users, 0o600)
        self.assertEqual(mode_cible, 0o600)

    def test_bcrypt_yaml_redemarre_uniquement_son_conteneur_si_necessaire(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.yml"
            users.write_text(self._yaml_comptes(self.HASH_ANCIEN), encoding="utf-8")
            cible = Path(tmp) / "identifiants.txt"
            cible.write_text(
                "Dozzle - http://192.168.1.65:5801\n"
                "Utilisateur : dozzle_efae43\n"
                "Mot de passe  : ancien-mdp-dozzle\n",
                encoding="utf-8",
            )
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "ancien-mdp-dozzle",
                "http://192.168.1.65:5801",
            )
            chemin = self._fiche_bcrypt(tmp, cible, users)
            etat = {"redemarre": False, "docker": []}

            def faux_verif(url, compte, mdp):
                return etat["redemarre"]

            def faux_docker(moteur, arguments, **kwargs):
                etat["docker"].append(list(arguments))
                if arguments[:1] == ["restart"]:
                    etat["redemarre"] = True

                class Resultat:
                    returncode = 0
                    stdout = ""
                    stderr = ""

                return Resultat()

            with mock.patch.object(
                outils, "_hash_bcrypt", return_value=self.HASH_NOUVEAU
            ), mock.patch.object(
                outils, "_verifier_connexion_formulaire", faux_verif
            ), mock.patch.object(
                outils, "_commande_docker", faux_docker
            ), mock.patch.object(outils.time, "sleep"):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "dozzle", str(registre)
                )
            users_apres = users.read_text(encoding="utf-8")
        self.assertTrue(rapport["ok"], rapport)
        self.assertEqual(rapport["restarted"], ["dozzle"])
        self.assertEqual(etat["docker"], [["restart", "dozzle"]])
        self.assertIn("a été redémarré", rapport["message"])
        self.assertIn(self.HASH_NOUVEAU, users_apres)

    def test_bcrypt_yaml_echec_restaure_le_fichier_et_les_identifiants(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.yml"
            ancien_yaml = self._yaml_comptes(self.HASH_ANCIEN)
            users.write_text(ancien_yaml, encoding="utf-8")
            cible = Path(tmp) / "identifiants.txt"
            ancien_cible = (
                "Dozzle - http://192.168.1.65:5801\n"
                "Utilisateur : dozzle_efae43\n"
                "Mot de passe  : ancien-mdp-dozzle\n"
            )
            cible.write_text(ancien_cible, encoding="utf-8")
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "ancien-mdp-dozzle",
                "http://192.168.1.65:5801",
            )
            chemin = self._fiche_bcrypt(tmp, cible, users)
            docker_appels = []

            class Resultat:
                returncode = 0
                stdout = ""
                stderr = ""

            def faux_docker(moteur, arguments, **kwargs):
                docker_appels.append(list(arguments))
                return Resultat()

            with mock.patch.object(
                outils, "_hash_bcrypt", return_value=self.HASH_NOUVEAU
            ), mock.patch.object(
                outils, "_verifier_connexion_formulaire", return_value=False
            ), mock.patch.object(
                outils, "_commande_docker", faux_docker
            ), mock.patch.object(outils.time, "sleep"):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "dozzle", str(registre)
                )
            lu, erreur = outils.lire_comptes(str(registre))
            users_apres = users.read_text(encoding="utf-8")
            cible_apres = cible.read_text(encoding="utf-8")
        self.assertFalse(rapport["ok"])
        self.assertIn("ancien mot de passe a été remis", rapport["message"])
        self.assertEqual(users_apres, ancien_yaml)
        self.assertEqual(cible_apres, ancien_cible)
        self.assertEqual(erreur, "")
        self.assertEqual(
            lu["outils"]["dozzle"]["mot_de_passe"], "ancien-mdp-dozzle"
        )
        self.assertTrue(docker_appels)
        self.assertTrue(all(appel[:2] == ["restart", "dozzle"] for appel in docker_appels))

    def test_bcrypt_yaml_refuse_un_compte_different_dans_le_fichier(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.yml"
            ancien_yaml = self._yaml_comptes(self.HASH_ANCIEN)
            users.write_text(ancien_yaml, encoding="utf-8")
            cible = Path(tmp) / "identifiants.txt"
            ancien_cible = (
                "Dozzle - http://192.168.1.65:5801\n"
                "Utilisateur : autre_compte\n"
                "Mot de passe  : ancien-mdp-dozzle\n"
            )
            cible.write_text(ancien_cible, encoding="utf-8")
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "ancien-mdp-dozzle",
                "http://192.168.1.65:5801",
            )
            chemin = self._fiche_bcrypt(tmp, cible, users)
            with mock.patch.object(outils, "_hash_bcrypt") as hash_mock:
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "dozzle", str(registre)
                )
            users_apres = users.read_text(encoding="utf-8")
            cible_apres = cible.read_text(encoding="utf-8")
        self.assertFalse(rapport["ok"])
        self.assertIn("autre compte", rapport["message"])
        hash_mock.assert_not_called()
        self.assertEqual(users_apres, ancien_yaml)
        self.assertEqual(cible_apres, ancien_cible)

    def test_bcrypt_yaml_signale_un_rollback_impossible(self):
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.yml"
            ancien_yaml = self._yaml_comptes(self.HASH_ANCIEN)
            users.write_text(ancien_yaml, encoding="utf-8")
            cible = Path(tmp) / "identifiants.txt"
            ancien_cible = (
                "Dozzle - http://192.168.1.65:5801\n"
                "Utilisateur : dozzle_efae43\n"
                "Mot de passe  : ancien-mdp-dozzle\n"
            )
            cible.write_text(ancien_cible, encoding="utf-8")
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "ancien-mdp-dozzle",
                "http://192.168.1.65:5801",
            )
            chemin = self._fiche_bcrypt(tmp, cible, users)
            vrai_ecrire = outils._ecrire_fichier_600
            etat = {"ecritures_users": 0}

            class Resultat:
                returncode = 0
                stdout = ""
                stderr = ""

            def faux_ecrire(chemin_cible, contenu):
                if os.path.abspath(chemin_cible) == os.path.abspath(str(users)):
                    etat["ecritures_users"] += 1
                    if etat["ecritures_users"] > 1:
                        raise OSError("disque plein")
                return vrai_ecrire(chemin_cible, contenu)

            with mock.patch.object(
                outils, "_hash_bcrypt", return_value=self.HASH_NOUVEAU
            ), mock.patch.object(
                outils, "_verifier_connexion_formulaire", return_value=False
            ), mock.patch.object(
                outils, "_commande_docker", return_value=Resultat()
            ), mock.patch.object(
                outils, "_ecrire_fichier_600", faux_ecrire
            ), mock.patch.object(outils.time, "sleep"):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "dozzle", str(registre)
                )
            users_apres = users.read_text(encoding="utf-8")
            cible_apres = cible.read_text(encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(registre))
        self.assertFalse(rapport["ok"])
        self.assertIn("n'a pas pu être remis", rapport["message"])
        self.assertIn(self.HASH_NOUVEAU, users_apres)
        self.assertEqual(cible_apres, ancien_cible)
        self.assertEqual(erreur, "")
        self.assertEqual(
            lu["outils"]["dozzle"]["mot_de_passe"], "ancien-mdp-dozzle"
        )

    def test_restaurer_local_signale_un_echec(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "dossier"
            cible.mkdir()
            registre = Path(tmp) / "registre.json"
            registre.write_text("{}", encoding="utf-8")
            restaure = outils._restaurer_local(
                str(cible), "contenu", True, str(registre), "{}", True
            )
            contenu_registre = registre.read_text(encoding="utf-8")
        self.assertFalse(restaure)
        self.assertEqual(contenu_registre, "{}")

    def test_dossier_inscriptible_ne_cree_pas_de_dossier(self):
        with tempfile.TemporaryDirectory() as tmp:
            absent = os.path.join(tmp, "absent", "encore")
            self.assertFalse(outils._dossier_inscriptible(absent))
            self.assertFalse(os.path.exists(os.path.dirname(absent)))

    @staticmethod
    def _serveur_pocketbase(
        etat,
        exiger_old=False,
        echec_users=False,
        echec_super=False,
        echec_retour_users=False,
        auth_users_ko=False,
    ):
        def faux(methode, url, payload=None, token="", timeout=8):
            etat.setdefault("appels", []).append((methode, url))
            if url.endswith("/_superusers/auth-with-password"):
                if (payload or {}).get("password") == etat["super"]:
                    return 200, {
                        "token": "tok-" + str(etat["super"]),
                        "record": {"id": "s1"},
                    }
                return 400, {}
            if url.endswith("/users/auth-with-password"):
                if auth_users_ko:
                    return 400, {}
                if (payload or {}).get("password") == etat["users"]:
                    return 200, {"token": "u-tok"}
                return 400, {}
            if methode == "GET" and "/api/collections/users/records" in url:
                if not str(token).startswith("tok-"):
                    return 403, {}
                return 200, {"items": [{"id": "u1", "email": etat["email"]}]}
            if methode == "PATCH" and url.endswith("/users/records/u1"):
                if echec_users:
                    return 400, {}
                if (
                    echec_retour_users
                    and (payload or {}).get("password") == "ancien-mdp-beszel"
                ):
                    return 400, {}
                if not str(token).startswith("tok-"):
                    return 403, {}
                if exiger_old and (payload or {}).get("oldPassword") != etat["users"]:
                    return 400, {}
                etat["users"] = str((payload or {}).get("password") or "")
                return 200, {}
            if methode == "PATCH" and url.endswith("/_superusers/records/s1"):
                if echec_super:
                    return 400, {}
                if not str(token).startswith(("tok-", "u-tok")):
                    return 403, {}
                if exiger_old and (payload or {}).get("oldPassword") != etat["super"]:
                    return 400, {}
                etat["super"] = str((payload or {}).get("password") or "")
                return 200, {}
            return 0, {}

        return faux

    def _fiche_pocketbase(self, tmp, cible):
        une_fiche = _fiche(
            outils=[
                _outil(
                    "beszel",
                    "Beszel",
                    ["beszel", "beszel-agent"],
                    5802,
                    health_url="http://127.0.0.1:5802/api/health",
                    reinitialisation={
                        "kind": "pocketbase",
                        "container": "beszel",
                        "account": "admin@servlefchr.local",
                        "file": str(cible),
                    },
                )
            ]
        )
        return _ecrire(une_fiche, tmp)

    def test_pocketbase_change_les_deux_comptes_et_met_a_jour_le_registre(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants.txt"
            cible.write_text(
                "Beszel - http://192.168.1.65:5802\n"
                "Email : admin@servlefchr.local\n"
                "Mot de passe  : ancien-mdp-beszel\n",
                encoding="utf-8",
            )
            registre = self._registre_avec(
                tmp,
                "beszel",
                "admin@servlefchr.local",
                "ancien-mdp-beszel",
                "http://192.168.1.65:5802",
            )
            chemin = self._fiche_pocketbase(tmp, cible)
            etat = {
                "email": "admin@servlefchr.local",
                "users": "ancien-mdp-beszel",
                "super": "ancien-mdp-beszel",
                "appels": [],
            }
            docker_appels = []
            with mock.patch.object(
                outils, "_http_json", self._serveur_pocketbase(etat)
            ), mock.patch.object(
                outils, "_commande_docker", lambda *a, **k: docker_appels.append(a)
            ):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "beszel", str(registre)
                )
            cible_apres = cible.read_text(encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(registre))
        self.assertTrue(rapport["ok"], rapport)
        self.assertEqual(docker_appels, [])
        self.assertEqual(rapport["restarted"], [])
        self.assertEqual(etat["users"], etat["super"])
        self.assertNotEqual(etat["users"], "ancien-mdp-beszel")
        self.assertIn("Email : admin@servlefchr.local", cible_apres)
        self.assertNotIn("ancien-mdp-beszel", cible_apres)
        mdp = etat["users"]
        self.assertNotIn(mdp, json.dumps(rapport, ensure_ascii=False))
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["beszel"]["mot_de_passe"], mdp)
        self.assertEqual(
            lu["outils"]["beszel"]["url"], "http://192.168.1.65:5802"
        )
        self.assertTrue(
            any(
                methode == "POST" and url.endswith("/users/auth-with-password")
                for methode, url in etat["appels"]
            )
        )

    def test_pocketbase_reessaie_avec_ancien_mot_de_passe_si_requis(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants.txt"
            cible.write_text(
                "Beszel - http://192.168.1.65:5802\n"
                "Email : admin@servlefchr.local\n"
                "Mot de passe  : ancien-mdp-beszel\n",
                encoding="utf-8",
            )
            registre = self._registre_avec(
                tmp,
                "beszel",
                "admin@servlefchr.local",
                "ancien-mdp-beszel",
                "http://192.168.1.65:5802",
            )
            chemin = self._fiche_pocketbase(tmp, cible)
            etat = {
                "email": "admin@servlefchr.local",
                "users": "ancien-mdp-beszel",
                "super": "ancien-mdp-beszel",
                "appels": [],
            }
            with mock.patch.object(
                outils, "_http_json", self._serveur_pocketbase(etat, exiger_old=True)
            ):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "beszel", str(registre)
                )
        self.assertTrue(rapport["ok"], rapport)
        self.assertEqual(etat["users"], etat["super"])
        self.assertNotEqual(etat["users"], "ancien-mdp-beszel")

    def test_pocketbase_echec_restaure_les_comptes_et_les_fichiers(self):
        for cas in ("auth", "users", "super", "super_rollback", "verification"):
            with self.subTest(cas=cas), tempfile.TemporaryDirectory() as tmp:
                cible = Path(tmp) / "identifiants.txt"
                ancien_contenu = (
                    "Beszel - http://192.168.1.65:5802\n"
                    "Email : admin@servlefchr.local\n"
                    "Mot de passe  : ancien-mdp-beszel\n"
                )
                cible.write_text(ancien_contenu, encoding="utf-8")
                registre = self._registre_avec(
                    tmp,
                    "beszel",
                    "admin@servlefchr.local",
                    "ancien-mdp-beszel",
                    "http://192.168.1.65:5802",
                )
                chemin = self._fiche_pocketbase(tmp, cible)
                etat = {
                    "email": "admin@servlefchr.local",
                    "users": "ancien-mdp-beszel",
                    "super": "ancien-mdp-beszel",
                    "appels": [],
                }
                serveur = self._serveur_pocketbase(
                    etat,
                    echec_users=(cas == "users"),
                    echec_super=(cas in ("super", "super_rollback")),
                    echec_retour_users=(cas == "super_rollback"),
                    auth_users_ko=(cas == "verification"),
                )
                if cas == "auth":
                    etat["super"] = "autre-mdp"
                with mock.patch.object(outils, "_http_json", serveur):
                    rapport = outils.reinitialiser_mot_de_passe(
                        chemin, "beszel", str(registre)
                    )
                cible_apres = cible.read_text(encoding="utf-8")
                lu, erreur = outils.lire_comptes(str(registre))
                self.assertFalse(rapport["ok"])
                if cas == "super_rollback":
                    self.assertNotEqual(etat["users"], "ancien-mdp-beszel")
                    self.assertIn(
                        "n'a pas pu être entièrement remis", rapport["message"]
                    )
                else:
                    self.assertEqual(etat["users"], "ancien-mdp-beszel")
                self.assertEqual(
                    etat["super"],
                    "autre-mdp" if cas == "auth" else "ancien-mdp-beszel",
                )
                self.assertEqual(cible_apres, ancien_contenu)
                self.assertEqual(erreur, "")
                self.assertEqual(
                    lu["outils"]["beszel"]["mot_de_passe"],
                    "ancien-mdp-beszel",
                )
                self.assertNotIn("ancien-mdp-beszel", json.dumps(rapport))

    def test_statut_donne_la_raison_quand_le_changement_est_indisponible(self):
        with tempfile.TemporaryDirectory() as tmp:
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "dozzle",
                        "Dozzle",
                        ["dozzle"],
                        5801,
                        health_url="http://127.0.0.1:5801/healthcheck",
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)
            registre = self._registre_avec(
                tmp,
                "dozzle",
                "dozzle_efae43",
                "mdp-secret-statut",
                "http://192.168.1.65:5801",
            )
            with mock.patch.object(
                outils, "_lire_conteneurs", return_value=(_conteneurs(["dozzle"]), "")
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin, str(registre))
        outil = rapport["tools"][0]
        self.assertFalse(outil["can_reset_password"])
        self.assertIn("indisponible", outil["reset_password_reason"])
        self.assertTrue(outil["has_credentials"])
        self.assertNotIn("mdp-secret-statut", json.dumps(rapport))


class ComptesOutilsTest(unittest.TestCase):
    def _registre(self, dossier):
        chemin = Path(dossier) / "outils-entretien.json"
        outils.ecrire_comptes(
            str(chemin),
            {
                "outils": {
                    "glitchtip": {
                        "url": "http://127.0.0.1:5800",
                        "identifiant": "admin@fabsuite.local",
                        "mot_de_passe": "secret-registre-1234567890",
                        "cree_le": "2026-12-27T14:50:00+00:00",
                        "note": "Compte admin dedie FabLab Suite.",
                    }
                }
            },
        )
        return chemin

    def test_statut_dit_si_un_compte_existe_sans_jamais_donner_le_mot_de_passe(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin_fiche = _ecrire(_fiche(), tmp)
            registre = self._registre(tmp)
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(
                    _conteneurs(
                        ["glitchtip-web", "dozzle", "diun", "glitchtip-worker", "glitchtip-postgres", "glitchtip-redis"]
                    ),
                    "",
                ),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin_fiche, str(registre))
        par_id = {o["id"]: o for o in rapport["tools"]}
        self.assertTrue(par_id["glitchtip"]["has_credentials"])
        self.assertEqual(par_id["glitchtip"]["identifiant"], "admin@fabsuite.local")
        self.assertEqual(
            par_id["glitchtip"]["credentials_created_at"],
            "2026-12-27T14:50:00+00:00",
        )
        self.assertFalse(par_id["dozzle"]["has_credentials"])
        self.assertEqual(par_id["dozzle"]["identifiant"], "")
        self.assertNotIn("secret-registre-1234567890", json.dumps(rapport))

    def test_credentials_rend_le_compte_et_refuse_un_outil_inconnu(self):
        with tempfile.TemporaryDirectory() as tmp:
            registre = self._registre(tmp)
            compte = outils.credentials(str(registre), "glitchtip")
            absent = outils.credentials(str(registre), "dozzle")
            invalide = outils.credentials(str(registre), "../glitchtip")
            sans_fichier = outils.credentials(str(Path(tmp) / "absent.json"), "glitchtip")
        self.assertTrue(compte["ok"])
        self.assertEqual(compte["identifiant"], "admin@fabsuite.local")
        self.assertEqual(compte["mot_de_passe"], "secret-registre-1234567890")
        self.assertEqual(compte["url"], "http://127.0.0.1:5800")
        self.assertIn("Compte admin", compte["note"])
        self.assertFalse(absent["ok"])
        self.assertIn("Aucun identifiant", absent["message"])
        self.assertFalse(invalide["ok"])
        self.assertFalse(sans_fichier["ok"])

    def test_registre_ecrit_en_600_et_refuse_un_schema_inconnu(self):
        with tempfile.TemporaryDirectory() as tmp:
            registre = self._registre(tmp)
            texte = registre.read_text(encoding="utf-8")
            donnees = json.loads(texte)
            if os.name != "nt":
                mode = stat.S_IMODE(os.stat(registre).st_mode)
            else:
                mode = 0o600
            invalide = Path(tmp) / "invalide.json"
            invalide.write_text(json.dumps({"schema": 99, "outils": {}}), encoding="utf-8")
            lu, erreur = outils.lire_comptes(str(invalide))
        self.assertEqual(donnees["schema"], 1)
        self.assertEqual(donnees["outils"]["glitchtip"]["identifiant"], "admin@fabsuite.local")
        self.assertEqual(mode, 0o600)
        self.assertIsNone(lu)
        self.assertIn("schéma", erreur)

    def test_sync_importe_les_fichiers_texte_declares_par_la_fiche(self):
        with tempfile.TemporaryDirectory() as tmp:
            dozzle_txt = Path(tmp) / "dozzle.txt"
            dozzle_txt.write_text(
                "Dozzle - http://127.0.0.1:5801\nUtilisateur : Steven\nMot de passe : mdp-dozzle-123\n",
                encoding="utf-8",
            )
            hc_txt = Path(tmp) / "healthchecks.txt"
            hc_txt.write_text(
                "Healthchecks - http://127.0.0.1:5803\nCompte : contact@example.org\nMot de passe : mdp-hc-456\nNotifications ntfy (sans compte) : sujet\n",
                encoding="utf-8",
            )
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "dozzle",
                        "Dozzle",
                        ["dozzle"],
                        5801,
                        comptes={"fichier": str(dozzle_txt)},
                    ),
                    _outil(
                        "healthchecks",
                        "Healthchecks",
                        ["healthchecks"],
                        5803,
                        comptes={"fichier": str(hc_txt)},
                    ),
                    _outil("diun", "Diun", ["diun"], None),
                ]
            )
            chemin_fiche = _ecrire(une_fiche, tmp)
            registre = Path(tmp) / "outils-entretien.json"
            rapport = outils.sync_comptes(str(chemin_fiche), str(registre))
            lu, erreur = outils.lire_comptes(str(registre))
        self.assertTrue(rapport["ok"])
        self.assertEqual(sorted(rapport["imported"]), ["dozzle", "healthchecks"])
        self.assertEqual(rapport["ignored"], [])
        self.assertNotIn("mdp-dozzle-123", json.dumps(rapport))
        self.assertNotIn("mdp-hc-456", json.dumps(rapport))
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["dozzle"]["identifiant"], "Steven")
        self.assertEqual(lu["outils"]["dozzle"]["mot_de_passe"], "mdp-dozzle-123")
        self.assertEqual(
            lu["outils"]["dozzle"]["url"], "http://127.0.0.1:5801"
        )
        self.assertEqual(
            lu["outils"]["healthchecks"]["identifiant"], "contact@example.org"
        )
        self.assertEqual(lu["outils"]["healthchecks"]["mot_de_passe"], "mdp-hc-456")
        self.assertTrue(lu["outils"]["dozzle"]["cree_le"])
        self.assertNotIn("diun", lu["outils"])

    def test_reinitialisation_met_a_jour_le_registre_unique_sans_exposer_le_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            registre = Path(tmp) / "outils-entretien.json"
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web"],
                        5800,
                        reinitialisation={
                            "kind": "django",
                            "container": "glitchtip-web",
                            "account": "admin@fabsuite.local",
                            "file": str(cible),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)

            class Resultat:
                returncode = 0
                stdout = "RESET_OK\n"
                stderr = ""

            with mock.patch.object(outils.subprocess, "run", return_value=Resultat()):
                rapport = outils.reinitialiser_mot_de_passe(
                    chemin, "glitchtip", str(registre)
                )
            contenu = cible.read_text(encoding="utf-8")
            mot_de_passe = contenu.split("Mot de passe : ", 1)[1].splitlines()[0]
            lu, erreur = outils.lire_comptes(str(registre))
            mode = stat.S_IMODE(os.stat(registre).st_mode) if os.name != "nt" else 0o600
        self.assertTrue(rapport["ok"], rapport)
        self.assertTrue(rapport["comptes_updated"])
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["glitchtip"]["identifiant"], "admin@fabsuite.local")
        self.assertEqual(lu["outils"]["glitchtip"]["mot_de_passe"], mot_de_passe)
        self.assertEqual(lu["outils"]["glitchtip"]["url"], "http://127.0.0.1:5800")
        self.assertEqual(mode, 0o600)
        self.assertNotIn(mot_de_passe, json.dumps(rapport, ensure_ascii=False))

    def test_reset_sans_chemin_explicite_met_a_jour_le_registre_par_defaut(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / "identifiants-admin.txt"
            registre = Path(tmp) / "outils-entretien.json"
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "glitchtip",
                        "GlitchTip",
                        ["glitchtip-web"],
                        5800,
                        reinitialisation={
                            "kind": "django",
                            "container": "glitchtip-web",
                            "account": "admin@fabsuite.local",
                            "file": str(cible),
                        },
                    )
                ]
            )
            chemin = _ecrire(une_fiche, tmp)

            class Resultat:
                returncode = 0
                stdout = "RESET_OK\n"
                stderr = ""

            with mock.patch.object(
                outils, "_chemin_comptes_defaut", return_value=str(registre)
            ), mock.patch.object(outils.subprocess, "run", return_value=Resultat()):
                rapport = outils.reinitialiser_mot_de_passe(chemin, "glitchtip")
            lu, erreur = outils.lire_comptes(str(registre))
        self.assertTrue(rapport["ok"], rapport)
        self.assertTrue(rapport["comptes_updated"])
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["glitchtip"]["identifiant"], "admin@fabsuite.local")

    def test_statut_importe_automatiquement_un_registre_absent_sans_fuiter(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "dozzle.txt"
            source.write_text(
                "Dozzle - http://192.168.1.65:5801\nUtilisateur : Steven\nMot de passe : mdp-auto-789\n",
                encoding="utf-8",
            )
            une_fiche = _fiche(
                outils=[
                    _outil(
                        "dozzle",
                        "Dozzle",
                        ["dozzle"],
                        5801,
                        comptes={"fichier": str(source)},
                    )
                ]
            )
            chemin_fiche = _ecrire(une_fiche, tmp)
            registre = Path(tmp) / "outils-entretien.json"
            with mock.patch.object(
                outils,
                "_lire_conteneurs",
                return_value=(_conteneurs(["dozzle"]), ""),
            ), mock.patch.object(outils, "_lire_memoires", return_value={}), mock.patch.object(
                outils, "_sonder", return_value=(True, "HTTP 200")
            ):
                rapport = outils.statut(chemin_fiche, str(registre))
            lu, erreur = outils.lire_comptes(str(registre))
            registre_present = registre.is_file()
        self.assertTrue(registre_present)
        self.assertEqual(erreur, "")
        self.assertEqual(lu["outils"]["dozzle"]["mot_de_passe"], "mdp-auto-789")
        self.assertTrue(rapport["tools"][0]["has_credentials"])
        self.assertNotIn("mdp-auto-789", json.dumps(rapport))

    def test_registre_malforme_signale_une_erreur(self):
        with tempfile.TemporaryDirectory() as tmp:
            registre = Path(tmp) / "outils-entretien.json"
            registre.write_text(
                json.dumps({"schema": 1, "outils": {"glitchtip": {"identifiant": "x"}}}),
                encoding="utf-8",
            )
            lu, erreur = outils.lire_comptes(str(registre))
            compte = outils.credentials(str(registre), "glitchtip")
        self.assertIsNone(lu)
        self.assertIn("invalides", erreur)
        self.assertFalse(compte["ok"])

    def test_cli_credentials_et_status_acceptent_le_registre(self):
        with tempfile.TemporaryDirectory() as tmp:
            registre = self._registre(tmp)
            with mock.patch.object(
                outils, "statut", return_value={"ok": True, "tools": []}
            ) as statut_mock, mock.patch("sys.stdout"):
                code = outils.main(
                    [
                        "status",
                        "--fiche",
                        str(Path(tmp) / "fiche.json"),
                        "--comptes",
                        str(registre),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(statut_mock.call_args[0][1], str(registre))


class CarteOutilsFrontTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node introuvable")
    def test_rendu_et_boutons_de_la_carte_outils(self):
        resultat = subprocess.run(
            [
                shutil.which("node"),
                str(RACINE / "tests/js/outils_check.js"),
                str(RACINE / "web/js/app.js"),
            ],
            cwd=str(RACINE),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        scenarios = json.loads(resultat.stdout)["scenarios"]
        normal = scenarios["normal"]
        self.assertEqual(normal["badge"], "EN MARCHE")
        self.assertEqual(
            normal["ids"],
            ["glitchtip", "dozzle", "beszel", "diun", "healthchecks"],
        )
        self.assertTrue(normal["contientHealthchecks"])
        self.assertFalse(normal["contientScrutiny"])
        self.assertIn("Ouvrir", normal["libellesHealthchecks"])
        self.assertIn("Journaux", normal["libellesHealthchecks"])
        self.assertIn("Redémarrer", normal["libellesHealthchecks"])
        self.assertNotIn("Sauvegarder", normal["libellesHealthchecks"])
        self.assertIn(
            "Réinitialiser le mot de passe Healthchecks",
            normal["libellesHealthchecks"],
        )
        self.assertIn(
            "Réinitialiser le mot de passe Dozzle", normal["libellesDozzle"]
        )
        self.assertIn(
            "Réinitialiser le mot de passe Beszel", normal["libellesBeszel"]
        )
        self.assertEqual(normal["pastille"], "\U0001F7E2")
        self.assertIn("Ouvrir", normal["libellesGlitchtip"])
        self.assertIn("Journaux", normal["libellesGlitchtip"])
        self.assertIn("Redémarrer", normal["libellesGlitchtip"])
        self.assertIn("Sauvegarder", normal["libellesGlitchtip"])
        self.assertIn("Réinitialiser le mot de passe GlitchTip", normal["libellesGlitchtip"])
        self.assertTrue(normal["versionVisible"])
        descriptions = {d["id"]: d for d in normal["descriptions"]}
        self.assertEqual(
            descriptions["glitchtip"]["texte"],
            "Remonte les erreurs des apps pour comprendre ce qui plante.",
        )
        self.assertEqual(
            descriptions["healthchecks"]["texte"],
            "Surveille les tâches prévues : sauvegardes et reboot.",
        )
        for identifiant in normal["ids"]:
            self.assertEqual(descriptions[identifiant]["count"], 1)
        vide = scenarios["descriptionVide"]
        self.assertEqual(vide["badge"], "EN MARCHE")
        self.assertEqual(vide["ids"], ["dozzle", "beszel"])
        for description in vide["descriptions"]:
            self.assertEqual(description["count"], 0)
            self.assertEqual(description["texte"], "")
        self.assertIn("Dozzle", vide["textes"][0])
        self.assertIn("Beszel", vide["textes"][1])
        self.assertIn("Ouvrir", vide["boutons"][0])
        maison = scenarios["outilInconnu"]
        self.assertEqual(maison["ids"], ["outil-maison"])
        self.assertEqual(maison["description"], "Surveille un service maison.")
        self.assertEqual(maison["nombreDescriptions"], 1)
        self.assertIn("Outil maison", maison["texte"])
        arrete = scenarios["arrete"]
        self.assertEqual(arrete["badge"], "ATTENTION")
        self.assertEqual(arrete["pastille"], "\U0001F534")
        self.assertIn("arrêté", arrete["texte"])
        inconnu = scenarios["inconnu"]
        self.assertEqual(inconnu["badge"], "ÉTAT INCONNU")
        self.assertEqual(inconnu["pastille"], "\U0001F7E1")
        self.assertTrue(inconnu["contientEtatInconnu"])
        self.assertFalse(inconnu["contientArrete"])
        fiche = scenarios["ficheInconnue"]
        self.assertEqual(fiche["badge"], "ÉTAT INCONNU")
        self.assertEqual(fiche["pastille"], "\U0001F7E1")
        self.assertTrue(fiche["contientEtatInconnu"])
        self.assertTrue(fiche["contientRegenerer"])
        self.assertEqual(fiche["nombreLignes"], 1)
        indisponible = scenarios["resetIndisponible"]
        self.assertTrue(indisponible["present"])
        self.assertTrue(indisponible["disabled"])
        self.assertIn("indisponible", indisponible["title"])
        self.assertIn("méthode absente", indisponible["raisonVisible"])
        self.assertEqual(indisponible["appels"], [])
        actions = scenarios["actions"]
        self.assertEqual(
            actions["appels"],
            [
                ["outils_open_url", "glitchtip"],
                ["outils_open_logs", "glitchtip"],
                ["outils_backup", "glitchtip"],
                ["outils_restart", "glitchtip"],
                ["outils_reset_password", "glitchtip"],
                ["outils_credentials", "glitchtip"],
            ],
        )
        self.assertFalse(actions["motDePasseAffiche"])
        self.assertTrue(actions["fichierAffiche"])
        self.assertTrue(actions["blocPresent"])
        self.assertEqual(
            actions["motDePasseUneFois"], actions["secretUneFoisAttendu"]
        )
        self.assertFalse(actions["secretDansStatut"])
        self.assertTrue(actions["copieSecret"])
        self.assertTrue(actions["blocFerme"])
        self.assertTrue(actions["champVideApresFermeture"])
        identifiants = scenarios["identifiants"]
        self.assertIn("Ouvrir", identifiants["boutons"])
        self.assertIn("Identifiants", identifiants["boutons"])
        self.assertIn(["outils_credentials", "glitchtip"], identifiants["appels"])
        self.assertIn("http://192.168.1.65:5800", identifiants["textePanneau"])
        self.assertIn("admin@fabsuite.local", identifiants["textePanneau"])
        self.assertFalse(identifiants["motDePasseDansTexte"])
        self.assertTrue(identifiants["urlPresente"])
        self.assertTrue(identifiants["identifiantPresent"])
        self.assertEqual(
            identifiants["etatInitial"],
            {"champPresent": True, "champMasque": True, "valeurChamp": ""},
        )
        self.assertEqual(
            identifiants["etatAffiche"],
            {
                "champMasque": False,
                "valeurChamp": "SECRET-OUTIL-A-NE-PAS-AFFICHER",
                "bouton": "Masquer le mot de passe",
            },
        )
        self.assertIn("SECRET-OUTIL-A-NE-PAS-AFFICHER", identifiants["copies"])
        self.assertIn("admin@fabsuite.local", identifiants["copies"])
        self.assertFalse(identifiants["secretDansStatut"])
        self.assertTrue(identifiants["panneauFerme"])

    def test_aucune_valeur_d_outil_en_dur_dans_la_carte_et_le_module(self):
        interdits = (
            "glitchtip",
            "dozzle",
            "beszel",
            "diun",
            "scrutiny",
            "5800",
            "5801",
            "5802",
            "5803",
            "glitchtip-web",
            "docker.sock",
        )
        interdits_descriptions = (
            "remonte les erreurs des apps",
            "affiche les journaux des conteneurs",
            "montre la mémoire, le processeur",
            "prévient quand une image a une nouvelle version",
            "surveille les tâches prévues",
            "surveille la santé du disque",
        )
        for rel in (
            "web/js/app.js",
            "web/index.html",
            "fabsuite_outils.py",
            "fabsuite_ssh_gui.py",
        ):
            texte = (RACINE / rel).read_text(encoding="utf-8").lower()
            for interdit in interdits_descriptions:
                with self.subTest(fichier=rel, description=interdit):
                    self.assertNotIn(interdit, texte)
        for rel in ("web/js/app.js", "web/index.html", "fabsuite_outils.py"):
            texte = (RACINE / rel).read_text(encoding="utf-8").lower()
            for interdit in interdits:
                with self.subTest(fichier=rel, interdit=interdit):
                    self.assertNotIn(interdit, texte)


class CommandeDockerEncodageTest(unittest.TestCase):
    def test_commande_docker_decode_cp1252_et_cp850(self):
        for encodage, texte in (("cp1252", "Série"), ("cp850", "activé")):
            sortie = (texte + "\n").encode(encodage)
            resultat = subprocess.CompletedProcess(
                [], 0, stdout=sortie, stderr=b""
            )
            with mock.patch.object(
                outils.subprocess, "run", return_value=resultat
            ) as run:
                proc = outils._commande_docker(SNAP, ["ps"], timeout=5)
            self.assertEqual(proc.stdout.strip(), texte)
            self.assertNotIn("text", run.call_args.kwargs)
            self.assertNotIn("encoding", run.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
