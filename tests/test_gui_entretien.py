"""Tests du backend « Entretien » du lanceur : etat, analyse, reglages.

Le module `suite_entretien.py` porte les garde-fous (un snapshot valide n'est
jamais supprime). Ces tests-ci verifient ce que le GUI en fait : il relit le
dernier passage, distingue l'analyse du menage, et explique clairement quand
une etape demande le mot de passe administrateur.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import fabsuite_fiche as fiche_mod  # noqa: E402
import fabsuite_ssh_gui as gui  # noqa: E402


def _backend():
    backend = object.__new__(gui.FabSuiteBackend)
    backend.state = {"run_mode": "ssh"}
    backend._action_running = False
    backend._is_local_mode = lambda: False
    backend._require_connection = lambda: None
    backend._ensure_remote_helper_ready = lambda: "/home/steven/fabsuite-installer"
    backend._upload_module = lambda *a, **k: None
    backend._log = lambda *a, **k: None
    backend.health_save_env = lambda valeurs: {"ok": True}
    return backend


RAPPORT = {
    "mode": "analyse",
    "date": "2026-12-15T00:20:00+01:00",
    "snapshots": {
        "total": 6,
        "valides": 6,
        "invalides": 0,
        "age_min_jours": 14,
        "a_purger": [],
        "purgers": [],
        "espace": 0,
    },
    "images": {"filtre": "168h", "images_protegees": 12, "espace": 0, "fait": False},
    "journaux": {"taille_max": "300M", "espace": 0, "fait": False, "raison": ""},
    "services": {"en_echec": [], "remis": [], "raison": ""},
    "refusees": [],
    "espace_total": 0,
}


class StatutTest(unittest.TestCase):
    def test_lit_le_dernier_passage_et_le_prochain(self):
        backend = _backend()
        contenu = json.dumps({"date": "2026-12-14T04:00:00+01:00", "espace": 1234})
        sortie = (
            "[maintenance-timer] backup_dir=/home/steven/backup-fabsuite\n"
            "[maintenance-timer] invalid_age_days=14\n"
            "[maintenance-timer] journal_max=300M\n"
            "[maintenance-timer] calendar=Sun *-*-* 04:00:00\n"
            "[maintenance-timer] installed=1\n"
            "[maintenance-timer] active=active\n"
            "[maintenance-timer] next=Tue 2026-12-16 04:00:00 CET\n"
            "[maintenance-timer] state=/home/steven/backup-fabsuite/entretien.state\n"
            f"[maintenance-timer] state_content={contenu}\n"
        )
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (0, sortie)
        etat = backend.entretien_status()
        self.assertEqual(etat["error"], "")
        self.assertTrue(etat["installed"])
        self.assertEqual(etat["active"], "active")
        self.assertEqual(etat["next"], "Tue 2026-12-16 04:00:00 CET")
        self.assertEqual(etat["invalid_age_days"], "14")
        self.assertEqual(etat["journal_max"], "300M")
        self.assertEqual(etat["dernier"]["espace"], 1234)

    def test_helper_sans_entretien_dit_de_mettre_a_jour(self):
        backend = _backend()
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            1,
            "usage: fabsuite-ubuntu.sh <action>",
        )
        etat = backend.entretien_status()
        self.assertIn("helper", etat["error"].lower())


class LancerTest(unittest.TestCase):
    def test_analyse_n_emploie_jamais_l_action_qui_supprime(self):
        backend = _backend()
        appels = []

        def capture(action, timeout_sec=60):
            appels.append(action)
            return 0, "[entretien] mode=analyse code=0\n" + json.dumps(RAPPORT)

        backend._run_helper_action_capture = capture
        resultat = backend.entretien_run(True)
        self.assertTrue(resultat["ok"])
        self.assertTrue(resultat["dry_run"])
        self.assertEqual(appels, ["entretien-analyse"])
        self.assertIn("rien n'a été supprimé", resultat["message"])

    def test_menage_emploie_l_action_qui_applique(self):
        backend = _backend()
        appels = []
        rapport = dict(RAPPORT, mode="appliquer")
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            appels.append(action) or (0, json.dumps(rapport))
        )
        resultat = backend.entretien_run(False)
        self.assertTrue(resultat["ok"])
        self.assertEqual(appels, ["entretien-appliquer"])

    def test_etapes_sans_droits_expliquent_le_mot_de_passe(self):
        backend = _backend()
        rapport = dict(
            RAPPORT,
            mode="appliquer",
            refusees=[
                {"etape": "journaux", "raison": "non faite, mot de passe requis"},
                {"etape": "services", "raison": "non faite, mot de passe requis"},
            ],
        )
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            3,
            json.dumps(rapport),
        )
        resultat = backend.entretien_run(False)
        self.assertTrue(resultat["ok"])
        self.assertIn("mot de passe administrateur", resultat["action"])
        self.assertIn("Mettre à jour la suite", resultat["action"])
        self.assertEqual(len(resultat["refus"]), 2)

    def test_reponse_illisible_dit_quoi_faire(self):
        backend = _backend()
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            2,
            "[entretien] ERROR: suite_entretien.py introuvable.",
        )
        resultat = backend.entretien_run(True)
        self.assertFalse(resultat["ok"])
        self.assertTrue(resultat["action"])

    def test_parse_garde_la_derniere_ligne_json(self):
        sortie = (
            "[entretien] bruit\n"
            '{"mode": "analyse", "essai": 1}\n'
            "[entretien] mode=analyse code=0\n"
        )
        self.assertEqual(gui.FabSuiteBackend._parse_entretien_rapport(sortie), {"essai": 1, "mode": "analyse"})
        self.assertEqual(gui.FabSuiteBackend._parse_entretien_rapport("rien"), {})


class ReglagesTest(unittest.TestCase):
    def test_age_invalide_refuse_sans_rien_enregistrer(self):
        backend = _backend()
        enregistre = []
        backend.health_save_env = lambda valeurs: enregistre.append(valeurs) or {}
        resultat = backend.entretien_save_settings({"invalid_age_days": "quatorze"})
        self.assertFalse(resultat["ok"])
        self.assertEqual(enregistre, [])

    def test_taille_de_journaux_invalide_refusee(self):
        backend = _backend()
        resultat = backend.entretien_save_settings({"journal_max": "beaucoup"})
        self.assertFalse(resultat["ok"])
        self.assertIn("300M", resultat["action"])

    def test_heure_du_dimanche_devient_un_calendrier(self):
        backend = _backend()
        enregistre = []
        appels = []
        backend.health_save_env = lambda valeurs: enregistre.append(valeurs) or {}
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            appels.append(action) or (0, "[maintenance-timer] installed=1\n")
        )
        resultat = backend.entretien_save_settings(
            {"invalid_age_days": "21", "journal_max": "500M", "heure": "05:30"}
        )
        self.assertTrue(resultat["ok"])
        self.assertEqual(
            enregistre,
            [
                {
                    "FABSUITE_MAINTENANCE_INVALID_AGE_DAYS": "21",
                    "FABSUITE_MAINTENANCE_JOURNAL_MAX": "500M",
                    "FABSUITE_MAINTENANCE_ON_CALENDAR": "Sun *-*-* 05:30:00",
                }
            ],
        )
        self.assertEqual(appels, ["install-maintenance-timer"])

    def test_enregistrement_reel_ajoute_les_cles_absentes_de_l_env(self):
        """Sans les cles FABSUITE_MAINTENANCE_* dans le fichier, le code les ajoute."""
        backend = _backend()
        backend.health_save_env = gui.FabSuiteBackend.health_save_env.__get__(
            backend, gui.FabSuiteBackend
        )
        backend._resolve_remote_dir = lambda: "/home/steven/fabsuite-installer"
        contenu = (
            "# Configuration existante\n"
            "FABSUITE_NOTIFY_EMAIL=ancien@exemple.org\n"
            "AUTRE_VALEUR=gardee\n"
        )
        ecrit = {}
        backend._read_remote_text = lambda path: ecrit.get("texte", contenu)
        backend._write_remote_env = lambda path, texte: ecrit.update({"texte": texte})
        appels = []
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            appels.append(action) or (0, "[maintenance-timer] installed=1\n")
        )

        resultat = backend.entretien_save_settings(
            {"invalid_age_days": "21", "journal_max": "500M", "heure": "05:30"}
        )

        self.assertTrue(resultat["ok"], resultat)
        texte = ecrit["texte"]
        self.assertIn("FABSUITE_MAINTENANCE_INVALID_AGE_DAYS='21'", texte)
        self.assertIn("FABSUITE_MAINTENANCE_JOURNAL_MAX='500M'", texte)
        self.assertIn("FABSUITE_MAINTENANCE_ON_CALENDAR='Sun *-*-* 05:30:00'", texte)
        self.assertIn("AUTRE_VALEUR=gardee", texte)
        self.assertIn("FABSUITE_NOTIFY_EMAIL=ancien@exemple.org", texte)
        self.assertEqual(appels, ["install-maintenance-timer"])

    def test_enregistrement_refuse_une_valeur_hors_format(self):
        backend = _backend()
        backend.health_save_env = gui.FabSuiteBackend.health_save_env.__get__(
            backend, gui.FabSuiteBackend
        )
        backend._resolve_remote_dir = lambda: "/home/steven/fabsuite-installer"
        resultat = backend.health_save_env(
            {"FABSUITE_MAINTENANCE_ON_CALENDAR": "Sun *-*-* 04:00:00; rm -rf /"}
        )

        self.assertIn("error", resultat)
        self.assertIn("Sun *-*-* HH:MM:00", resultat["error"])

    def test_timer_non_installe_dit_quoi_faire(self):
        backend = _backend()
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            1,
            "[maintenance-timer] ERROR: systemctl refuse.",
        )
        resultat = backend.entretien_save_settings({"invalid_age_days": "14"})
        self.assertFalse(resultat["ok"])
        self.assertTrue(resultat["action"])

    def test_enregistrement_reussi_dit_que_le_mot_de_passe_du_compte_a_servi(self):
        backend = _backend()
        backend._run_helper_action_capture = lambda action, timeout_sec=60: (
            0,
            gui.MESSAGE_SUDO_COMPTE_REUSSI
            + "\n[maintenance-timer] installed=1\n",
        )
        resultat = backend.entretien_save_settings({"invalid_age_days": "14"})
        self.assertTrue(resultat["ok"])
        self.assertIn(gui.MESSAGE_SUDO_COMPTE_REUSSI, resultat["message"])


class OutilsBackendTest(unittest.TestCase):
    def _prep(self, backend, fiche, note=""):
        backend._outils_preparer_fiche = lambda: (
            {
                "fiche": fiche,
                "remote_dir": "/home/steven/fabsuite-installer",
                "module": "/home/steven/fabsuite-installer/fabsuite_outils.py",
                "fiche_path": "/home/steven/fabsuite-install-state.json",
                "comptes_path": "/home/steven/fabsuite-installer/outils-entretien.json",
                "note": note,
            },
            "",
        )
        return backend

    def test_status_fiche_inconnue_dit_etat_inconnu_et_propose_rafraichir(self):
        backend = _backend()
        backend._outils_preparer_fiche = lambda: (
            None,
            "État inconnu : la fiche d'état de l'installation est absente ou illisible.",
        )
        etat = backend.outils_status()
        self.assertFalse(etat["ok"])
        self.assertTrue(etat["unknown"])
        self.assertEqual(etat["tools"], [])
        self.assertIn("État inconnu", etat["error"])
        self.assertIn("Rafraîchir", etat["action"])

    def test_status_appelle_le_module_avec_la_fiche_et_transmet_la_note(self):
        backend = _backend()
        fiche = {
            "outils": [
                {
                    "id": "glitchtip",
                    "label": "GlitchTip",
                    "containers": ["glitchtip-web"],
                    "port": 5800,
                    "local_url": "http://127.0.0.1:5800",
                    "health_url": "http://127.0.0.1:5800/_health/",
                }
            ]
        }
        self._prep(backend, fiche, note="Fiche régénérée.")
        commandes = []
        sortie = json.dumps({"ok": True, "tools": [{"id": "glitchtip"}]})
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande) or (0, sortie)
        )
        etat = backend.outils_status()
        self.assertTrue(etat["ok"])
        self.assertEqual(etat["fiche_note"], "Fiche régénérée.")
        self.assertEqual(len(commandes), 1)
        self.assertIn("fabsuite_outils.py status", commandes[0])
        self.assertIn("/home/steven/fabsuite-install-state.json", commandes[0])
        self.assertIn("--comptes /home/steven/fabsuite-installer/outils-entretien.json", commandes[0])

    def test_action_refuse_un_outil_absent_et_ne_renvoie_jamais_le_mot_de_passe(self):
        backend = _backend()
        fiche = {
            "outils": [{"id": "glitchtip", "label": "GlitchTip", "containers": ["glitchtip-web"]}]
        }
        self._prep(backend, fiche)
        commandes = []
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande)
            or (
                0,
                json.dumps(
                    {
                        "ok": True,
                        "message": "fait",
                        "password": "ne-doit-jamais-sortir",
                    }
                ),
            )
        )
        resultat = backend.outils_restart("glitchtip")
        self.assertTrue(resultat["ok"])
        self.assertNotIn("password", resultat)
        self.assertEqual(len(commandes), 1)
        self.assertIn("--outil glitchtip", commandes[0])
        refuse = backend.outils_restart("absent")
        self.assertFalse(refuse["ok"])
        self.assertEqual(len(commandes), 1)

    def test_reinitialisation_transmet_le_registre_unique_pour_les_quatre_outils(self):
        backend = _backend()
        fiche = {
            "outils": [
                {"id": outil_id, "label": libelle, "containers": [conteneur]}
                for outil_id, libelle, conteneur in (
                    ("glitchtip", "GlitchTip", "glitchtip-web"),
                    ("dozzle", "Dozzle", "dozzle"),
                    ("beszel", "Beszel", "beszel"),
                    ("healthchecks", "Healthchecks", "healthchecks"),
                )
            ]
        }
        self._prep(backend, fiche)
        commandes = []
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append((commande, kwargs))
            or (0, json.dumps({"ok": True, "message": "fait"}))
        )
        for outil_id in ("glitchtip", "dozzle", "beszel", "healthchecks"):
            with self.subTest(outil=outil_id):
                resultat = backend.outils_reset_password(outil_id)
                self.assertTrue(resultat["ok"])
                commande, kwargs = commandes[-1]
                self.assertIn("reset-password", commande)
                self.assertIn(f"--outil {outil_id}", commande)
                self.assertIn(
                    "--comptes /home/steven/fabsuite-installer/outils-entretien.json",
                    commande,
                )
                self.assertFalse(kwargs.get("log_output", True))

    def test_identifiants_lus_a_la_demande_sans_journaliser_ni_donner_le_mot_de_passe_au_statut(self):
        backend = _backend()
        fiche = {
            "outils": [
                {
                    "id": "glitchtip",
                    "label": "GlitchTip",
                    "containers": ["glitchtip-web"],
                    "port": 5800,
                    "local_url": "http://127.0.0.1:5800",
                }
            ]
        }
        self._prep(backend, fiche)
        backend._registration_host_for_server = lambda: "192.168.1.50"
        commandes = []
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append((commande, kwargs))
            or (
                0,
                json.dumps(
                    {
                        "ok": True,
                        "outil": "glitchtip",
                        "identifiant": "admin@fabsuite.local",
                        "mot_de_passe": "secret-outil-123456",
                        "cree_le": "2026-12-27T14:50:00+00:00",
                        "note": "Compte admin dedie.",
                    }
                ),
            )
        )
        resultat = backend.outils_credentials("glitchtip")
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["url"], "http://192.168.1.50:5800/")
        self.assertEqual(resultat["identifiant"], "admin@fabsuite.local")
        self.assertEqual(resultat["mot_de_passe"], "secret-outil-123456")
        commande, kwargs = commandes[0]
        self.assertIn("credentials", commande)
        self.assertIn("--comptes /home/steven/fabsuite-installer/outils-entretien.json", commande)
        self.assertIn("--outil glitchtip", commande)
        self.assertNotIn("secret-outil-123456", commande)
        self.assertFalse(kwargs.get("log_output", True))

    def test_identifiants_refusent_un_outil_inconnu_ou_le_mode_local(self):
        backend = _backend()
        self._prep(backend, {"outils": [{"id": "glitchtip", "label": "GlitchTip", "containers": ["glitchtip-web"]}]})
        backend._exec_remote_capture = lambda *a, **k: (0, "{}")
        invalide = backend.outils_credentials("../glitchtip")
        absent = backend.outils_credentials("dozzle")
        backend._is_local_mode = lambda: True
        local = backend.outils_credentials("glitchtip")
        self.assertFalse(invalide["ok"])
        self.assertFalse(absent["ok"])
        self.assertFalse(local["ok"])

    def test_journaux_ouvre_le_lecteur_de_la_fiche_sur_le_bon_conteneur(self):
        backend = _backend()
        fiche = {
            "outils": [
                {
                    "id": "glitchtip",
                    "label": "GlitchTip",
                    "containers": ["glitchtip-web", "glitchtip-worker"],
                    "log_container": "glitchtip-web",
                    "local_url": "http://127.0.0.1:5800",
                },
                {
                    "id": "dozzle",
                    "label": "Dozzle",
                    "containers": ["dozzle"],
                    "local_url": "http://127.0.0.1:5801",
                    "logs_viewer": True,
                },
            ]
        }
        backend._outils_fiche_seule = lambda: (fiche, "/r", "")
        backend._registration_host_for_server = lambda: "192.168.1.50"
        with mock.patch.object(gui.webbrowser, "open") as ouvrir:
            resultat = backend.outils_open_logs("glitchtip")
        self.assertTrue(resultat["ok"])
        ouvrir.assert_called_once_with("http://192.168.1.50:5801/show?name=glitchtip-web")

    def test_la_carte_force_la_relecture_de_outils_json(self):
        backend = _backend()
        backend._resolve_remote_dir = lambda: "/home/steven/fabsuite-installer"
        backend._health_env_path = (
            lambda _rd: "/home/steven/fabsuite-installer/fabsuite-ubuntu.env"
        )
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0, "DOCKER_HOST=unix:///run/snap.docker/docker.sock\n"
        )
        appels = []
        fiche = {"outils": []}

        def fausse_fiche(rd, env_path, env_text, force=False):
            appels.append((rd, env_path, force))
            return fiche, ""

        backend._health_fiche = fausse_fiche
        lue, _rd, note = backend._outils_fiche_seule()
        self.assertEqual(lue, fiche)
        self.assertEqual(note, "")
        self.assertEqual(len(appels), 1)
        self.assertTrue(appels[0][2])

    def test_health_fiche_forcee_regenere_une_fiche_valide_et_relit_les_outils(self):
        backend = _backend()
        backend._health_fichier = lambda _rd, nom: f"/home/steven/{nom}"
        backend._health_canal_reel = lambda _marqueur, _texte: ("stable", True)
        modules = []
        backend._ensure_remote_fiche_module = lambda _rd: (
            modules.append("fiche") or "/home/steven/fabsuite-installer/fabsuite_fiche.py"
        )
        ancienne = fiche_mod.construire_fiche(
            {"DOCKER_HOST": "unix:///run/snap.docker/docker.sock"},
            "/home/steven/fablab-suite",
            "stable",
        )
        outil = {
            "id": "diun",
            "label": "Diun",
            "containers": ["diun"],
            "port": None,
            "local_url": "",
            "health_url": "",
            "health_kind": "container",
        }
        nouvelle = fiche_mod.construire_fiche(
            {"DOCKER_HOST": "unix:///run/snap.docker/docker.sock"},
            "/home/steven/fablab-suite",
            "stable",
            outils=[outil],
        )
        lectures = []
        commandes = []

        def capture(commande, **kwargs):
            commandes.append(commande)
            if commande.startswith("cat "):
                lectures.append(1)
                return 0, json.dumps(
                    nouvelle if len(lectures) > 1 else ancienne
                )
            return 0, json.dumps(nouvelle)

        backend._exec_remote_capture = capture
        lue, note = backend._health_fiche(
            "/home/steven/fabsuite-installer",
            "/home/steven/fabsuite-installer/fabsuite-ubuntu.env",
            "DOCKER_HOST=unix:///run/snap.docker/docker.sock\n",
            force=True,
        )
        self.assertEqual(note, "")
        self.assertEqual(modules, ["fiche"])
        self.assertEqual(lue["outils"], [outil])
        self.assertTrue(any("regenerer" in commande for commande in commandes))

    def test_ouvrir_utilise_l_url_de_la_fiche_et_refuse_un_outil_sans_page(self):
        backend = _backend()
        fiche = {
            "outils": [
                {
                    "id": "glitchtip",
                    "label": "GlitchTip",
                    "containers": ["glitchtip-web"],
                    "local_url": "http://127.0.0.1:5800/base",
                },
                {
                    "id": "diun",
                    "label": "Diun",
                    "containers": ["diun"],
                    "local_url": "",
                },
            ]
        }
        backend._outils_fiche_seule = lambda: (fiche, "/r", "")
        backend._registration_host_for_server = lambda: "192.168.1.50"
        with mock.patch.object(gui.webbrowser, "open") as ouvrir:
            resultat = backend.outils_open_url("glitchtip")
            refus = backend.outils_open_url("diun")
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["url"], "http://192.168.1.50:5800/base")
        self.assertFalse(refus["ok"])
        ouvrir.assert_called_once_with("http://192.168.1.50:5800/base")


if __name__ == "__main__":
    unittest.main()
