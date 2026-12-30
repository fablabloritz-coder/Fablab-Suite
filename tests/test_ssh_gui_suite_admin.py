"""Tests du compte de secours unique dans le centre de contrôle.

Le backend ne fait que lancer l'action du helper du canal actif ; le travail
sur les cinq bases est fait par `suite_admin.py`. Ces tests figent le contrat :
identifiant + mot de passe par stdin, jamais dans la commande, le journal ou la
réponse ; canal bêta ciblé quand il tourne ; état unifié ou différent ; carte
présente en mode simple comme en mode avancé.
"""

import json
import sys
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

import fabsuite_ssh_gui  # noqa: E402

HTML = ROOT / "web" / "index.html"
APP_JS = ROOT / "web" / "js" / "app.js"
APP_CSS = ROOT / "web" / "css" / "app.css"
HELPER = ROOT / "fabsuite-ubuntu.sh"
BETA_HELPER = ROOT / "fabsuite_beta.sh"

MOT_DE_PASSE = "Nouveau-Secret_123"


def sortie_json(donnees, lignes=()):
    morceaux = [f"[suite-admin] {ligne}" for ligne in lignes]
    morceaux.extend(
        f"[suite-admin] {ligne}"
        for ligne in json.dumps(donnees, ensure_ascii=False, indent=2).splitlines()
    )
    return "\n".join(morceaux)


SORTIE_OK = sortie_json(
    {
        "results": [
            {
                "app": "fabhome",
                "session_version": 2,
                "password": MOT_DE_PASSE,
            },
            {
                "app": "fabtrack",
                "session_version": 2,
                "password": MOT_DE_PASSE,
            },
            {
                "app": "fabinventory",
                "session_version": 3,
                "password": MOT_DE_PASSE,
            },
        ],
        "errors": [],
    },
    lignes=(
        "Compte admin partagé des cinq applications",
        "Les applications peuvent rester démarrées ou arrêtées.",
    ),
)

SORTIE_ERREUR = sortie_json(
    {
        "results": [],
        "errors": [{"app": "fabinventory", "error": "base introuvable"}],
    }
)

SORTIE_PARTIEL = sortie_json(
    {
        "results": [
            {
                "app": "fabhome",
                "session_version": 2,
                "password": MOT_DE_PASSE,
            },
            {
                "app": "fabtrack",
                "session_version": 2,
                "password": MOT_DE_PASSE,
            },
        ],
        "errors": [
            {
                "app": "fabboard",
                "error": "dossier de données non accessible en écriture "
                "(droits root) : /srv/FabBoard/data.",
            }
        ],
    }
)

SORTIE_AUDIT = sortie_json(
    {
        "results": [
            {
                "app": "fabhome",
                "session_version": 2,
                "password": MOT_DE_PASSE,
                "audit_error": "audit non écrit : permission refusée",
            }
        ],
        "errors": [],
    }
)

SORTIE_ARGUMENT_INCONNU = "\n".join(
    [
        "[suite-admin] usage: suite_admin.py [-h] {auth} ...",
        "[suite-admin] suite_admin.py: error: unrecognized arguments: "
        "--password-stdin",
        "[suite-admin] Réinitialisation incomplète : certaines applications "
        "ont échoué.",
    ]
)

SORTIE_ETAT_UNIFIE = sortie_json(
    {
        "apps": [
            {"app": app, "exists": True, "username": "secours.fablab", "error": ""}
            for app in (
                "fabhome",
                "fabtrack",
                "pretgo",
                "fabboard",
                "fabinventory",
            )
        ],
        "unified": True,
        "different": False,
        "username": "secours.fablab",
        "errors": [],
    }
)

SORTIE_ETAT_DIFFERENT = sortie_json(
    {
        "apps": [
            {"app": "fabhome", "exists": True, "username": "admin", "error": ""},
            {"app": "fabtrack", "exists": True, "username": "secours", "error": ""},
            {"app": "pretgo", "exists": False, "username": "", "error": ""},
            {"app": "fabboard", "exists": True, "username": "admin", "error": ""},
            {
                "app": "fabinventory",
                "exists": True,
                "username": "admin",
                "error": "",
            },
        ],
        "unified": False,
        "different": True,
        "username": "",
        "errors": [],
    }
)


class SuiteAdminBackendTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = fabsuite_ssh_gui.DEFAULT_MONOREPO_URL
        self.commandes = []
        self.logs = []
        self.sortie = SORTIE_OK
        self.code = 0
        self.backend._require_connection = lambda: None
        self.backend._is_local_mode = lambda: False
        self.backend._ensure_remote_helper_ready = lambda: "/opt/fabsuite"
        self.backend._ensure_remote_admin_module = lambda dossier: (
            "",
            "2026-12-22-compte-secours-v51",
        )
        self.backend.beta_status = lambda: {
            "active_channel": "stable",
            "beta_containers": 0,
            "error": "",
            "beta_dir": "",
        }
        self.backend._log = lambda message: self.logs.append(message)
        self.backend._exec_remote_capture = self._capture

    def _capture(self, commande, **kwargs):
        self.commandes.append((commande, kwargs))
        return self.code, self.sortie

    def _reset(self, **kwargs):
        params = {
            "username": "secours.fablab",
            "password": MOT_DE_PASSE,
            "password_confirm": MOT_DE_PASSE,
        }
        params.update(kwargs)
        return self.backend.suite_admin_reset(**params)

    def test_envoie_identifiant_et_mot_de_passe_par_stdin(self):
        resultat = self._reset()

        self.assertTrue(resultat["ok"])
        self.assertEqual(len(self.commandes), 1)
        commande, kwargs = self.commandes[0]
        self.assertIn("reset-suite-admin --confirm", commande)
        self.assertIn("--username secours.fablab", commande)
        self.assertIn("--password-stdin", commande)
        self.assertNotIn("--generate", commande)
        self.assertNotIn(MOT_DE_PASSE, commande)
        self.assertEqual(kwargs["stdin_data"], MOT_DE_PASSE + "\n")
        self.assertFalse(kwargs["log_output"])
        self.assertEqual(kwargs["timeout_sec"], 300)
        self.assertNotIn("password", resultat)
        self.assertNotIn(MOT_DE_PASSE, json.dumps(resultat, ensure_ascii=False))

    def test_rend_les_cinq_apps_sans_le_mot_de_passe(self):
        resultat = self._reset()

        self.assertEqual(
            [app["app"] for app in resultat["apps"]],
            ["fabhome", "fabtrack", "fabinventory"],
        )
        self.assertEqual(resultat["error"], "")
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(resultat["warnings"], [])
        self.assertEqual(resultat["username"], "secours.fablab")
        self.assertEqual(resultat["channel"], "stable")
        self.assertNotIn("password", resultat)

    def test_un_echec_partiel_nomme_les_apps_sans_secret(self):
        self.code = 1
        self.sortie = SORTIE_PARTIEL

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertEqual(
            [app["app"] for app in resultat["apps"]], ["fabhome", "fabtrack"]
        )
        self.assertEqual(resultat["apps"][0]["version"], 2)
        self.assertEqual(resultat["errors"][0]["app"], "fabboard")
        self.assertIn("droits root", resultat["error"])
        self.assertNotIn("lis les lignes", resultat["error"])
        self.assertNotIn(MOT_DE_PASSE, json.dumps(resultat, ensure_ascii=False))

    def test_un_audit_refuse_reste_un_succes_avec_avertissement(self):
        self.sortie = SORTIE_AUDIT

        resultat = self._reset()

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(resultat["warnings"][0]["app"], "fabhome")
        self.assertIn("audit non écrit", resultat["warnings"][0]["error"])

    def test_le_mot_de_passe_ne_finit_pas_dans_le_journal(self):
        self._reset()

        journal = "\n".join(self.logs)
        self.assertNotIn(MOT_DE_PASSE, journal)
        self.assertNotIn(MOT_DE_PASSE, repr(self.backend.state))
        self.assertIn("Compte de secours des cinq applications réinitialisé", journal)

    def test_une_erreur_n_affiche_aucun_mot_de_passe(self):
        self.code = 1
        self.sortie = SORTIE_ERREUR

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertNotIn("password", resultat)
        self.assertIn("fabinventory", resultat["error"])
        self.assertIn("base introuvable", resultat["error"])
        self.assertIn("échec", "\n".join(self.logs))

    def test_identifiant_invalide_refuse_sans_lancer_de_commande(self):
        resultat = self._reset(username="nom invalide!")

        self.assertFalse(resultat["ok"])
        self.assertIn("identifiant", resultat["error"].lower())
        self.assertEqual(self.commandes, [])

    def test_mots_de_passe_differents_refuses_sans_commande(self):
        resultat = self._reset(password_confirm="Autre-Secret_123")

        self.assertFalse(resultat["ok"])
        self.assertIn("ne correspondent pas", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_mot_de_passe_trop_court_refuse_sans_commande(self):
        resultat = self._reset(password="12345", password_confirm="12345")

        self.assertFalse(resultat["ok"])
        self.assertIn("6 caractères", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_mode_local_refuse_sans_lancer_de_commande(self):
        self.backend._is_local_mode = lambda: True

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("SSH", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_hors_connexion_refuse_sans_lancer_de_commande(self):
        def refuse():
            raise fabsuite_ssh_gui.NonConnecte("pas de session")

        self.backend._require_connection = refuse

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertEqual(self.commandes, [])

    def test_deux_clics_ne_lancent_qu_un_seul_reset(self):
        self.backend._suite_admin_en_cours = True

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("déjà en cours", resultat["error"])
        self.assertEqual(self.commandes, [])

    def test_le_canal_beta_utilise_le_helper_beta_et_pas_le_stable(self):
        self.backend.beta_status = lambda: {
            "active_channel": "beta",
            "beta_containers": 2,
            "error": "",
            "beta_dir": "/home/fablab/fablab-suite-beta",
        }
        self.backend._beta_remote_script = lambda: "/opt/fabsuite/fabsuite_beta.sh"
        self.backend._ensure_beta_admin_module = lambda dossier: (
            "",
            "/opt/fabsuite/suite_admin.py",
        )

        resultat = self._reset()

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["channel"], "beta")
        self.assertEqual(resultat["channel_label"], "bêta")
        commande, kwargs = self.commandes[0]
        self.assertIn("fabsuite_beta.sh reset-suite-admin --confirm", commande)
        self.assertNotIn("fabsuite-ubuntu.sh", commande)
        self.assertEqual(kwargs["stdin_data"], MOT_DE_PASSE + "\n")

    def test_canal_actif_inconnu_refuse_sans_deviner_les_conteneurs(self):
        self.backend.beta_status = lambda: {
            "beta_containers": 2,
            "error": "",
        }
        canal, _etat, erreur = self.backend._suite_admin_channel_info()
        self.assertEqual(canal, "")
        self.assertIn("canal actif", erreur.lower())

        self.backend.beta_status = lambda: {
            "beta_containers": 0,
            "error": "",
        }
        canal, _etat, erreur = self.backend._suite_admin_channel_info()
        self.assertEqual(canal, "")
        self.assertIn("canal actif", erreur.lower())

    def test_canal_affiche_suit_le_marqueur_pas_les_conteneurs_beta(self):
        etat = {
            "active_channel": "stable",
            "beta_containers": 2,
            "stable_installed": True,
            "beta_installed": True,
            "error": "",
        }
        actif, canaux = self.backend._simple_channels_info(etat)
        self.assertEqual(actif, "stable")
        self.assertTrue(canaux["stable"]["active"])
        self.assertFalse(canaux["beta"]["active"])
        self.backend.beta_status = lambda: etat
        canal, _etat, erreur = self.backend._suite_admin_channel_info()
        self.assertEqual(canal, "stable")
        self.assertEqual(erreur, "")

        etat_beta = {
            "active_channel": "beta",
            "beta_containers": 0,
            "stable_installed": True,
            "beta_installed": True,
            "error": "",
        }
        actif, canaux = self.backend._simple_channels_info(etat_beta)
        self.assertEqual(actif, "beta")
        self.assertTrue(canaux["beta"]["active"])
        self.assertFalse(canaux["stable"]["active"])
        self.backend.beta_status = lambda: etat_beta
        canal, _etat, erreur = self.backend._suite_admin_channel_info()
        self.assertEqual(canal, "beta")
        self.assertEqual(erreur, "")

    def test_canal_refuse_si_docker_ne_repond_pas(self):
        self.backend.beta_status = lambda: {
            "beta_containers": 0,
            "docker_ok": False,
            "error": "",
        }
        canal, _etat, erreur = self.backend._suite_admin_channel_info()
        self.assertEqual(canal, "")
        self.assertIn("Docker", erreur)
        resultat = self._reset()
        self.assertFalse(resultat["ok"])
        self.assertEqual(self.commandes, [])

    def test_etat_lit_le_json_unifie(self):
        self.sortie = SORTIE_ETAT_UNIFIE

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["connected"])
        self.assertEqual(etat["channel"], "stable")
        self.assertTrue(etat["accounts_ok"])
        self.assertTrue(etat["unified"])
        self.assertFalse(etat["different"])
        self.assertEqual(etat["username"], "secours.fablab")
        self.assertEqual(len(etat["apps"]), 5)
        commande, kwargs = self.commandes[-1]
        self.assertIn("suite-admin-state --json", commande)
        self.assertFalse(kwargs["log_output"])
        self.assertNotIn(MOT_DE_PASSE, json.dumps(etat, ensure_ascii=False))

    def test_etat_lit_le_canal_beta(self):
        self.backend.beta_status = lambda: {
            "active_channel": "beta",
            "beta_containers": 1,
            "error": "",
            "beta_dir": "/home/fablab/fablab-suite-beta",
        }
        self.backend._beta_remote_script = lambda: "/opt/fabsuite/fabsuite_beta.sh"
        self.backend._ensure_beta_admin_module = lambda dossier: ("", "")
        self.sortie = SORTIE_ETAT_DIFFERENT

        etat = self.backend.suite_admin_state()

        self.assertEqual(etat["channel"], "beta")
        self.assertEqual(etat["channel_label"], "bêta")
        self.assertTrue(etat["accounts_ok"])
        self.assertFalse(etat["unified"])
        self.assertTrue(etat["different"])
        commande, _kwargs = self.commandes[-1]
        self.assertIn("fabsuite_beta.sh suite-admin-state --json", commande)
        self.assertNotIn("fabsuite-ubuntu.sh", commande)

    def test_etat_signale_les_comptes_differents(self):
        self.sortie = SORTIE_ETAT_DIFFERENT

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["different"])
        self.assertFalse(etat["unified"])
        self.assertEqual(
            [app["app"] for app in etat["apps"]],
            ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
        )

    def test_etat_lit_le_sso_du_canal_actif(self):
        def capture(commande, **kwargs):
            self.commandes.append((commande, kwargs))
            if commande.startswith("cat "):
                return 0, "FABSUITE_OIDC_ENABLED=1\n"
            return 0, SORTIE_ETAT_UNIFIE

        self.backend._exec_remote_capture = capture

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["connected"])
        self.assertTrue(etat["sso"])
        self.assertTrue(etat["unified"])

    def test_etat_illisible_dit_pourquoi_sans_planter(self):
        self.code = 2
        self.sortie = "[suite-admin] ERREUR: action inconnue."

        etat = self.backend.suite_admin_state()

        self.assertTrue(etat["connected"])
        self.assertFalse(etat["accounts_ok"])
        self.assertIn("action inconnue", etat["accounts_error"])

    def test_parser_etat_sans_json(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_state(
            "bruit", 1
        )
        self.assertFalse(resultat["accounts_ok"])
        self.assertTrue(resultat["different"])
        self.assertIn("code 1", resultat["accounts_error"])

    def test_une_phrase_de_suivi_apres_le_json_ne_casse_pas_le_parsing(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            SORTIE_OK
            + "\n[suite-admin] Réinitialisation incomplète : certaines applications ont échoué.",
            1,
            secret=MOT_DE_PASSE,
        )

        self.assertNotIn("password", resultat)
        self.assertFalse(resultat["ok"])
        self.assertIn("code 1", resultat["error"])
        self.assertNotIn("lis les lignes", resultat["error"])
        self.assertNotIn(MOT_DE_PASSE, resultat["output"])

    def test_un_code_2_sans_sortie_dit_la_commande_et_le_code(self):
        self.code = 2
        self.sortie = ""

        resultat = self._reset()

        self.assertFalse(resultat["ok"])
        self.assertIn("code 2", resultat["error"])
        self.assertIn("Commande :", resultat["error"])
        self.assertIn("reset-suite-admin", resultat["error"])
        self.assertIn("aucun texte", resultat["error"])
        self.assertIn("reconnecte", resultat["error"])
        self.assertNotEqual(resultat["error"], "La commande a échoué (code 2).")
        self.assertEqual(resultat["code"], 2)

    def test_un_code_2_argparse_dit_que_suite_admin_est_ancien(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            SORTIE_ARGUMENT_INCONNU,
            2,
            "cd /opt/fabsuite && ./fabsuite-ubuntu.sh reset-suite-admin "
            "--confirm --username secours --password-stdin",
        )

        self.assertFalse(resultat["ok"])
        self.assertIn("plus ancien", resultat["error"])
        self.assertIn("unrecognized arguments", resultat["error"])

    def test_le_parser_garde_les_15_dernieres_lignes(self):
        sortie = "\n".join(f"[suite-admin] ligne {i}" for i in range(1, 31))

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 2, "commande"
        )

        self.assertIn("ligne 16", resultat["error"])
        self.assertIn("ligne 30", resultat["error"])
        self.assertNotIn("ligne 15", resultat["error"])
        self.assertEqual(len(resultat["output_tail"]), 15)

    def test_la_sortie_complete_cache_le_mot_de_passe_et_le_sudo(self):
        self.backend.state["sudo_password"] = "Sudo-Secret_9"

        resultat = self._reset()

        self.assertNotIn(MOT_DE_PASSE, resultat["output"])
        self.assertNotIn("Sudo-Secret_9", resultat["output"])
        self.assertNotIn("Sudo-Secret_9", resultat["command"])
        self.assertNotIn(MOT_DE_PASSE, resultat["command"])
        self.assertIn("***", resultat["output"])

    def test_module_demarrage_ancien_ou_absent_est_renvoye(self):
        self.assertIn(
            fabsuite_ssh_gui.DEMARRAGE_API_MARKER,
            (ROOT / "fabsuite_demarrage.py").read_text(encoding="utf-8"),
        )
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._log = lambda message: None
        backend._exec_remote_capture = lambda commande, **kwargs: (1, "")
        envoyes = []
        backend._upload_module = lambda filename, remote_path, label: (
            envoyes.append((filename, remote_path))
        )

        module = backend._ensure_remote_demarrage_module("/opt/fabsuite")

        self.assertEqual(module, "/opt/fabsuite/fabsuite_demarrage.py")
        self.assertEqual(
            envoyes,
            [
                ("fabsuite_sortie.py", "/opt/fabsuite/fabsuite_sortie.py"),
                ("fabsuite_demarrage.py", "/opt/fabsuite/fabsuite_demarrage.py"),
            ],
        )

    def test_module_demarrage_a_jour_n_est_pas_renvoye(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._log = lambda message: None
        backend._exec_remote_capture = lambda commande, **kwargs: (0, "ok\n")
        envoyes = []
        backend._upload_module = lambda *args: envoyes.append(args)

        module = backend._ensure_remote_demarrage_module("/opt/fabsuite")

        self.assertEqual(module, "/opt/fabsuite/fabsuite_demarrage.py")
        self.assertEqual(envoyes, [])

    def test_un_suite_admin_a_jour_n_est_pas_renvoye(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-13-admin-compte-v36",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=1\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append

        note, _version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(note, "")
        self.assertEqual(envoyes, [])

    def test_un_suite_admin_ancien_est_envoye_avant_l_appel(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-21-demarrage-v50",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=0\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append
        logs = []
        backend._log = logs.append

        note, version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(
            envoyes, ["/home/fablab/fablab-suite/suite_admin.py"]
        )
        self.assertEqual(version, "2026-12-21-demarrage-v50")
        self.assertIn("mis à jour", note)
        self.assertTrue(any("suite_admin.py" in ligne for ligne in logs))

    def test_un_envoi_de_suite_admin_rate_ne_bloque_pas(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-21-demarrage-v50",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=/home/fablab/fablab-suite/suite_admin.py\nadmin_ok=0\n",
        )

        def refuse(chemin):
            raise RuntimeError("dossier en lecture seule")

        backend._upload_admin_module = refuse

        note, _version = backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertIn("n'a pas pu être mis à jour", note)
        self.assertIn("lecture seule", note)

    def test_un_suite_admin_absent_part_au_dossier_des_scripts(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._remote_helper_state = lambda dossier: {
            "helper_version": "2026-12-21-demarrage-v50",
            "install_dir": "/home/fablab/fablab-suite",
            "module_install": "/home/fablab/fablab-suite/suite_backup.py",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "chemin=\nadmin_ok=0\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append
        backend._log = lambda message: None

        backend._ensure_remote_admin_module("/opt/fabsuite")

        self.assertEqual(envoyes, ["/opt/fabsuite/suite_admin.py"])

    def test_le_module_beta_est_envoye_au_dossier_du_helper(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._exec_remote_capture = lambda commande, **kwargs: (
            0,
            "admin_ok=0\n",
        )
        envoyes = []
        backend._upload_admin_module = envoyes.append
        backend._log = lambda message: None

        note, chemin = backend._ensure_beta_admin_module("/opt/fabsuite")

        self.assertEqual(envoyes, ["/opt/fabsuite/suite_admin.py"])
        self.assertEqual(chemin, "/opt/fabsuite/suite_admin.py")
        self.assertIn("mis à jour", note)

    def test_le_masquage_gere_les_guillemets(self):
        masque = fabsuite_ssh_gui.FabSuiteBackend._mask_suite_admin_secrets

        self.assertEqual(
            masque("SUDO_PASSWORD='a'\"'\"'b' ./helper"),
            "SUDO_PASSWORD=*** ./helper",
        )
        self.assertEqual(
            masque('"password": "a\\"b"'),
            '"password": "***"',
        )

    def test_une_erreur_app_par_app_garde_la_ligne_action(self):
        sortie = "\n".join(
            [
                "[suite-admin] {",
                "[suite-admin]   \"results\": [],",
                "[suite-admin]   \"errors\": [{\"app\": \"fabhome\", "
                "\"error\": \"/data/admin_auth.json : lecture impossible "
                "(Permission denied)\"}]",
                "[suite-admin] }",
                "[suite-admin] ACTION: un administrateur doit rendre ces "
                "fichiers au compte qui fait tourner les applications.",
            ]
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 1
        )

        self.assertIn("fabhome", resultat["error"])
        self.assertIn("Permission denied", resultat["error"])
        self.assertIn("ACTION:", resultat["error"])

    def test_un_fichier_reste_a_root_est_un_avertissement(self):
        sortie = sortie_json(
            {
                "results": [
                    {
                        "app": "fabhome",
                        "session_version": 2,
                        "password": MOT_DE_PASSE,
                        "owner_error": "reste au proprietaire root",
                    }
                ],
                "errors": [],
            }
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 0
        )

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["warnings"][0]["app"], "fabhome")
        self.assertIn("root", resultat["warnings"][0]["error"])

    def test_la_methode_docker_est_lue_dans_la_sortie(self):
        sortie = (
            "[suite-admin] Méthode : Docker (conteneur root jetable, image "
            "fabhome), car le compte SSH ne peut pas écrire dans les dossiers "
            "de données.\n" + SORTIE_OK
        )

        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            sortie, 0, secret=MOT_DE_PASSE
        )

        self.assertTrue(resultat["ok"])
        self.assertIn("Docker", resultat["method"])
        self.assertNotIn("password", resultat)
        self.assertNotIn(MOT_DE_PASSE, resultat["output"])

    def test_un_docker_absent_est_nomme_sans_code_nu(self):
        resultat = fabsuite_ssh_gui.FabSuiteBackend._parse_suite_admin_output(
            "[suite-admin] ERREUR: le compte SSH ne peut pas écrire dans les "
            "dossiers de données, et docker est absent.\n"
            "[suite-admin] ACTION: un administrateur doit lancer « sudo chown "
            "-R steven:steven <dossier> ». Rien n'a été modifié.",
            1,
        )

        self.assertFalse(resultat["ok"])
        self.assertIn("docker est absent", resultat["error"])
        self.assertIn("sudo chown", resultat["error"])
        self.assertNotIn("La commande a échoué (code 1).", resultat["error"])

    def test_une_erreur_de_droits_nomme_le_chown(self):
        cause = fabsuite_ssh_gui.FabSuiteBackend._suite_admin_cause(
            "Permission denied: /srv/FabHome/data/admin_auth.json"
        )

        self.assertIn("Docker", cause)
        self.assertIn("sudo chown", cause)

    def test_une_sortie_illisible_ne_donne_pas_de_mot_de_passe(self):
        resultat = self.backend._parse_suite_admin_output("bruit sans JSON", 0)

        self.assertFalse(resultat["ok"])
        self.assertNotIn("password", resultat)
        self.assertIn("sans confirmer", resultat["error"])


class SuiteAdminMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = APP_CSS.read_text(encoding="utf-8")
        cls.helper = HELPER.read_text(encoding="utf-8")
        cls.beta_helper = BETA_HELPER.read_text(encoding="utf-8")

    def test_la_carte_unique_est_dans_les_deux_modes(self):
        self.assertEqual(self.html.count("data-suite-admin "), 2)
        simple = self.html[
            self.html.index('id="simpleShell"') : self.html.index('id="appShell"')
        ]
        avance = self.html[self.html.index('id="appShell"') :]
        self.assertIn("data-suite-admin", simple)
        self.assertIn("data-suite-admin", avance)
        for zone in (simple, avance):
            self.assertIn("data-suite-admin-username", zone)
            self.assertIn('data-suite-admin-password-input', zone)
            self.assertIn("data-suite-admin-password-confirm", zone)
            self.assertIn('type="password"', zone)
        self.assertEqual(self.html.count("data-suite-admin-password-input"), 2)
        self.assertNotIn("data-suite-admin-value", self.html)
        self.assertNotIn("data-suite-admin-password]", self.html)

    def test_la_phrase_explique_le_depannage_keycloak(self):
        self.assertIn(
            "Ce compte sert uniquement de dépannage si Keycloak ne répond pas",
            self.html,
        )
        self.assertIn("reste dans Keycloak et n'est pas touché", self.html)

    def test_le_gui_signale_les_comptes_differents_et_propose_d_unifier(self):
        self.assertIn("Comptes de secours différents selon les apps", self.js)
        self.assertIn("Unifier les cinq comptes", self.js)
        self.assertIn("data-suite-admin-different", self.html)
        self.assertIn("data-suite-admin-apps", self.html)

    def test_le_mot_de_passe_n_est_jamais_affiche_par_le_gui(self):
        debut = self.js.index("Compte de secours unique des cinq applications")
        fin = self.js.index('document.addEventListener("DOMContentLoaded"')
        carte = self.js[debut:fin]
        self.assertNotIn("reponse.password", carte)
        self.assertNotIn("data-suite-admin-value", carte)
        self.assertIn("data-suite-admin-password-input", carte)
        self.assertIn("eel.suite_admin_reset(nom, motDePasse, confirmation)", carte)
        self.assertNotIn("navigator.clipboard", carte)
        self.assertNotIn("execCommand", carte)

    def test_le_texte_dit_le_sso_et_la_deconnexion(self):
        self.assertIn("compte de secours local", self.js)
        self.assertIn("compte partagé des cinq applications", self.js)
        self.assertIn("Les sessions ouvertes sont fermées", self.js)
        self.assertIn(
            "Les données, les prêts et les autres comptes ne changent pas", self.js
        )
        self.assertIn("Mot de passe changé pour", self.js)

    def test_le_helper_porte_l_action_des_cinq_apps(self):
        self.assertIn("reset-suite-admin)", self.helper)
        self.assertIn("suite-admin-state)", self.helper)
        self.assertIn("run_reset_suite_admin", self.helper)
        self.assertIn("run_suite_admin_state", self.helper)
        self.assertIn("--app all", self.helper)
        self.assertIn("--data-dirs", self.helper)
        self.assertIn("--username", self.helper)
        self.assertIn("--password-stdin", self.helper)
        self.assertIn("FABINVENTORY_DB_PATH", self.helper)

    def test_le_helper_beta_porte_les_deux_actions(self):
        self.assertIn("cmd_reset_suite_admin", self.beta_helper)
        self.assertIn("cmd_suite_admin_state", self.beta_helper)
        self.assertIn("--username", self.beta_helper)
        self.assertIn("--password-stdin", self.beta_helper)
        self.assertIn("BETA_SUITE_ADMIN_DIRS", self.beta_helper)

    def test_les_styles_de_divergence_existent(self):
        self.assertIn(".suite-admin-alert--warn", self.css)
        self.assertIn(".suite-admin-form", self.css)
        self.assertIn(".suite-admin-status--ok", self.css)

    def test_la_sortie_complete_est_accessible_dans_les_deux_cartes(self):
        self.assertEqual(self.html.count("data-suite-admin-output-value"), 2)
        self.assertIn("readonly", self.html)
        self.assertIn("Ctrl+C", self.html)

    def test_le_parser_garde_les_symboles_de_statut(self):
        self.assertIn('"✓ "', self.js)
        self.assertIn('"! "', self.js)
        self.assertIn("suiteAdminResultText", self.js)
        self.assertIn("Échec pour", self.js)
        self.assertIn("audit non écrit", self.js)


if __name__ == "__main__":
    unittest.main()
