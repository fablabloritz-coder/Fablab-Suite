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
                vus["input"] = kwargs.get("input") or ""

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
        self.assertIn(json.dumps("admin@example.org"), vus["input"])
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
        self.assertNotIn("Réinitialiser le mot de passe Healthchecks", normal["libellesHealthchecks"])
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
        actions = scenarios["actions"]
        self.assertEqual(
            actions["appels"],
            [
                ["outils_open_url", "glitchtip"],
                ["outils_open_logs", "glitchtip"],
                ["outils_backup", "glitchtip"],
                ["outils_restart", "glitchtip"],
                ["outils_reset_password", "glitchtip"],
            ],
        )
        self.assertFalse(actions["motDePasseAffiche"])
        self.assertTrue(actions["fichierAffiche"])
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


if __name__ == "__main__":
    unittest.main()
