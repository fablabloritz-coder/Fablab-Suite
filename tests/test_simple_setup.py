"""Mise en route du mode simple : exposition, connexion, un seul bouton.

Trois familles de controles :

- le balisage : quatre choix d'exposition, deux choix de connexion, un seul
  bouton, une barre de progression et un resultat, sans toucher au mode
  avance ni aux boutons existants ;
- le pilote `tests/js/simple_setup_check.js` : libelles du bouton selon l'etat,
  SSO honnete, progression, succes, echec et arguments Eel ;
- le backend : lecture de l'etat, refus du SSO non configure, ordre impose
  (choix, fichiers, audit, puis install ou update) et messages d'echec.

Aucune connexion SSH reelle : les methodes distantes sont remplacees.
"""

import html as html_module
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_health  # noqa: E402
import fabsuite_ssh_gui  # noqa: E402

HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
CSS = ROOT / "web" / "css" / "app.css"
DRIVER = ROOT / "tests" / "js" / "simple_setup_check.js"
NODE = shutil.which("node")


class MiseEnRouteMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def _bloc(self):
        debut = self.html.index('id="simpleSetup"')
        fin = self.html.index('class="simple-actions"', debut)
        return self.html[debut:fin]

    def test_section_dans_le_mode_simple_avant_les_actions(self):
        self.assertLess(
            self.html.index('id="simpleSetup"'),
            self.html.index('class="simple-actions"'),
        )
        self.assertGreater(
            self.html.index('id="simpleSetup"'), self.html.index('id="simpleShell"')
        )
        self.assertIn('id="simpleInstallUpdate"', self.html)

    def test_quatre_expositions_et_deux_connexions(self):
        bloc = self._bloc()
        expositions = re.findall(
            r'name="simpleExposition" value="([^"]+)"', bloc
        )
        self.assertEqual(
            expositions, ["local-only", "local", "https-local", "domaine"]
        )
        connexions = re.findall(r'name="simpleConnexion" value="([^"]+)"', bloc)
        self.assertEqual(connexions, ["local", "sso"])
        self.assertIn("checked", bloc.split('value="local-only"', 1)[1][:40])

    def test_phrases_simples_et_sans_jargon(self):
        texte = " ".join(html_module.unescape(self._bloc()).split())
        self.assertIn("Les autres postes du FabLab y accèdent", texte)
        self.assertIn("Le mot de passe circule en clair", texte)
        self.assertIn("le trafic est chiffré", texte)
        self.assertIn("nom de domaine", texte)
        self.assertIn("Compte admin local", texte)
        self.assertIn("issue de secours", texte)
        self.assertNotIn("reverse proxy", texte.lower())
        self.assertNotIn("auto-signé", texte.lower())

    def test_un_seul_bouton_et_deroule_visible(self):
        bloc = self._bloc()
        self.assertEqual(bloc.count('id="simpleInstallUpdate"'), 1)
        self.assertNotIn("Installer les fichiers", bloc)
        self.assertIn('id="simpleProgress"', bloc)
        self.assertIn('id="simpleProgressBar"', bloc)
        self.assertIn('id="simpleResult"', bloc)
        self.assertIn("Les applications vont redémarrer", self.js)

    def test_css_et_charte(self):
        self.assertIn(".simple-setup {", self.css)
        self.assertIn(".simple-choice:has(input:checked)", self.css)
        self.assertIn(".simple-progress-bar", self.css)
        self.assertIn("transition: width 160ms", self.css)
        self.assertIn("@media (max-width: 700px)", self.css)

    def test_version_gui(self):
        self.assertIn("interface v2.50", self.html)


@unittest.skipUnless(NODE, "node introuvable : test de la mise en route ignore")
class MiseEnRouteJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [NODE, str(DRIVER), str(JS)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)

    def test_avant_connexion_le_bouton_est_inactif(self):
        avant = self.mesures["avantConnexion"]
        self.assertTrue(avant["bouton"]["disabled"])
        self.assertIn("Connecte-toi au serveur", avant["note"])

    def test_rien_installe_propose_installer(self):
        etat = self.mesures["rienInstalle"]
        self.assertEqual(etat["bouton"]["texte"], "Installer la suite")
        self.assertFalse(etat["bouton"]["disabled"])
        self.assertIn("Rien n'est encore installé", etat["note"])
        self.assertEqual(etat["choix"], {"exposition": "local", "connexion": "local"})

    def test_mise_a_jour_disponible(self):
        etat = self.mesures["miseAJour"]
        self.assertEqual(etat["bouton"]["texte"], "Mettre à jour la suite")
        self.assertIn("version plus récente", etat["note"])

    def test_a_jour_bouton_discret(self):
        etat = self.mesures["aJour"]
        self.assertEqual(etat["bouton"]["texte"], "Tout est à jour")
        self.assertTrue(etat["bouton"]["disabled"])

    def test_sso_non_configure_reste_honnete(self):
        etat = self.mesures["rienInstalle"]
        self.assertTrue(etat["ssoDisabled"])
        self.assertIn("Pas encore disponible sur ce serveur", etat["ssoTexte"])
        self.assertIn("compte admin local", etat["ssoTexte"].lower())

    def test_sso_disponible_et_choisi(self):
        etat = self.mesures["ssoDisponible"]
        self.assertFalse(etat["ssoDisabled"])
        self.assertIn("compte du lycée", etat["ssoTexte"])
        self.assertEqual(self.mesures["ssoChoisi"]["choix"]["connexion"], "sso")

    def test_changer_un_choix_propose_appliquer(self):
        etat = self.mesures["choixModifie"]
        self.assertEqual(etat["bouton"]["texte"], "Appliquer les choix")
        self.assertIn("redémarrer", etat["hint"])
        self.assertEqual(etat["choix"]["exposition"], "domaine")

    def test_progression_visible(self):
        etat = self.mesures["progression"]
        self.assertTrue(etat["visible"])
        self.assertEqual(etat["pourcentage"], "32 %")
        self.assertEqual(etat["largeur"], "32%")
        self.assertEqual(len(etat["etapes"]), 2)
        self.assertEqual(etat["etapes"][0]["className"], "is-done")
        self.assertEqual(etat["etapes"][1]["className"], "is-current")

    def test_succes_et_echec_en_une_phrase(self):
        succes = self.mesures["succes"]
        self.assertEqual(succes["className"], "simple-result")
        self.assertEqual(succes["titre"], "C'est prêt")
        echec = self.mesures["echec"]
        self.assertIn("simple-result--ko", echec["className"])
        self.assertIn("connexion au serveur", echec["message"])
        self.assertIn("À faire :", echec["action"])

    def test_appel_eel_avec_les_deux_choix(self):
        self.assertEqual(self.mesures["appel"], ["https-local", "local"])

    def test_cinq_adresses_dans_l_ordre(self):
        adresses = self.mesures["adresses"]
        self.assertEqual(
            [ligne["nom"] for ligne in adresses["lignes"]],
            ["FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory"],
        )
        self.assertEqual(adresses["lignes"][0]["url"], "http://192.168.1.50:3001")
        self.assertEqual(adresses["lignes"][0]["bouton"], "Ouvrir")
        self.assertIn("navigateur du poste", adresses["lead"])

    def test_ouvrir_passe_par_le_navigateur_du_poste(self):
        self.assertEqual(
            self.mesures["ouverture"],
            ["simple_open_url", ["http://192.168.1.50:3001"]],
        )

    def test_copier_la_liste_donne_une_adresse_par_ligne(self):
        lignes = self.mesures["copie"].splitlines()
        self.assertEqual(len(lignes), 5)
        self.assertEqual(lignes[0], "FabHome : http://192.168.1.50:3001")
        self.assertEqual(lignes[4], "FabInventory : http://192.168.1.50:5590")

    def test_local_seulement_montre_la_boucle_locale(self):
        etat = self.mesures["adressesLocalSeulement"]
        self.assertIn("ne répondent que sur le serveur", etat["lead"])
        self.assertEqual(etat["lignes"][0]["url"], "http://127.0.0.1:3001")
        self.assertEqual(len(etat["lignes"]), 5)

    def test_raccourci_propose_sur_windows(self):
        etat = self.mesures["raccourciPropose"]
        self.assertTrue(etat["visible"])
        self.assertEqual(etat["bouton"], "Poser un raccourci sur le bureau")
        self.assertIn("dernière version", etat["texte"])

    def test_raccourci_cree_et_memorise(self):
        etat = self.mesures["raccourciCree"]
        self.assertIn("C'est fait", etat["texte"])
        self.assertTrue(etat["boutonMasque"])
        self.assertEqual(etat["memorise"], "1")

    def test_raccourci_existant_propose_mise_a_jour(self):
        etat = self.mesures["raccourciExistant"]
        self.assertTrue(etat["visible"])
        self.assertIn("déjà sur le bureau", etat["texte"])
        self.assertIn("Mettre à jour", etat["bouton"])

    def test_raccourci_absent_sur_non_windows(self):
        self.assertFalse(self.mesures["raccourciNonWindows"]["visible"])

    def test_plus_tard_masque_et_memorise(self):
        etat = self.mesures["raccourciPlusTard"]
        self.assertFalse(etat["visible"])
        self.assertEqual(etat["memorise"], "1")

    def test_encart_vert_avec_la_date(self):
        encart = self.mesures["encartVert"]
        self.assertIn("simple-status--ok", encart["className"])
        self.assertEqual(encart["texte"], "Tout va bien, la suite est à jour.")
        self.assertEqual(encart["extra"], "Version active : 12/12/2026.")
        self.assertFalse(encart["action"])

    def test_encart_ambre_invite_au_bouton(self):
        encart = self.mesures["encartMiseAJour"]
        self.assertIn("simple-status--attention", encart["className"])
        self.assertEqual(encart["texte"], "Une mise à jour est disponible.")
        self.assertIn("plus récente", encart["hint"])
        self.assertTrue(encart["action"])

    def test_encart_rouge_garde_la_raison_et_renvoie_au_bandeau(self):
        encart = self.mesures["encartRouge"]
        self.assertIn("simple-status--blocked", encart["className"])
        self.assertIn("2 problèmes", encart["texte"])
        self.assertIn("bandeau", encart["hint"])
        self.assertFalse(encart["action"])


class MiseEnRouteBackendTest(unittest.TestCase):
    def _backend(self, env="FABSUITE_EXPOSITION='local'\nFABSUITE_OIDC_ENABLED='0'\n"):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh"}
        backend._action_running = False
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend._resolve_remote_dir = lambda: "/home/fablab/fablab-suite"
        backend._read_remote_text = lambda chemin: env
        backend._exec_remote_capture = lambda commande, timeout_sec=20, log_output=False: (
            0,
            "abc1234",
        )
        return backend

    def _etat(self, **valeurs):
        etat = {
            "stable_installed": True,
            "beta_installed": True,
            "beta_containers": 0,
            "stable_ahead": 0,
            "beta_ahead": 0,
        }
        etat.update(valeurs)
        return etat

    def test_plan_lit_installe_exposition_et_sso(self):
        backend = self._backend()
        backend.beta_status = lambda: self._etat(stable_commit="0f0fa3d")
        plan = backend.simple_plan()
        self.assertTrue(plan["ok"])
        self.assertTrue(plan["installed"])
        self.assertTrue(plan["update_available"])
        self.assertEqual(plan["exposition"], "local")
        self.assertEqual(plan["connexion"], "local")
        self.assertFalse(plan["sso_available"])

    def test_serveur_neuf_sans_cle_propose_local_seulement(self):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend.beta_status = lambda: self._etat(
            stable_installed=False, beta_installed=False
        )
        plan = backend.simple_plan()
        self.assertEqual(plan["exposition"], "local-only")
        self.assertEqual(plan["addresses"][0]["url"], "http://127.0.0.1:3001")

    def test_installation_existante_sans_cle_reste_en_reseau(self):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend.beta_status = lambda: self._etat()
        plan = backend.simple_plan()
        self.assertEqual(plan["exposition"], "local")
        self.assertEqual(plan["addresses"][0]["url"], "http://127.0.0.1:3001")

    def test_plan_a_jour_quand_la_version_distante_est_identique(self):
        backend = self._backend()
        backend.beta_status = lambda: self._etat(stable_commit="abc1234")
        plan = backend.simple_plan()
        self.assertFalse(plan["update_available"])
        self.assertEqual(plan["remote_error"], "")

    def test_plan_signale_une_version_distante_illisible(self):
        backend = self._backend()
        backend.beta_status = lambda: self._etat(stable_commit="0f0fa3d")

        def coupe(commande, timeout_sec=20, log_output=False):
            raise RuntimeError("reseau absent")

        backend._exec_remote_capture = coupe
        plan = backend.simple_plan()
        self.assertFalse(plan["update_available"])
        self.assertIn("reseau absent", plan["remote_error"])

    def test_plan_sso_disponible_avec_toutes_les_valeurs(self):
        env = "FABSUITE_EXPOSITION='domaine'\nFABSUITE_OIDC_ENABLED='1'\n"
        for cle in fabsuite_health.OIDC_REQUIRED:
            env += f"{cle}='valeur'\n"
        backend = self._backend(env)
        backend.beta_status = lambda: self._etat()
        plan = backend.simple_plan()
        self.assertTrue(plan["sso_available"])
        self.assertEqual(plan["connexion"], "sso")
        self.assertEqual(plan["exposition"], "domaine")

    def test_plan_refuse_le_mode_local(self):
        backend = self._backend()
        backend._is_local_mode = lambda: True
        self.assertIn("error", backend.simple_plan())

    def test_sso_non_configure_refuse_sans_rien_lancer(self):
        backend = self._backend()
        lance = []
        backend._run_async = lambda label, cible: lance.append(label)
        resultat = backend.simple_install_update("local", "sso")
        self.assertFalse(resultat["ok"])
        self.assertIn("SSO", resultat["titre"])
        self.assertIn("Compte admin local", resultat["action"])
        self.assertEqual(lance, [])

    def test_domaine_sans_nom_refuse_avec_action(self):
        backend = self._backend()
        resultat = backend.simple_install_update("domaine", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("domaine", resultat["titre"].lower())
        self.assertIn("interface avancée", resultat["action"])

    def test_exposition_inconnue_refusee(self):
        backend = self._backend()
        resultat = backend.simple_install_update("autre", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("Choix incomplet", resultat["titre"])

    def test_un_seul_geste_lance_le_worker(self):
        backend = self._backend()
        lance = []
        backend._run_async = lambda label, cible: lance.append(label)
        resultat = backend.simple_install_update("local", "local")
        self.assertTrue(resultat["started"])
        self.assertEqual(lance, ["Installer / mettre à jour"])

    def _worker(self, etat, env_avant="FABSUITE_EXPOSITION='local'\nFABSUITE_OIDC_ENABLED='0'\n"):
        backend = self._backend(env_avant)
        ordre = []
        progres = []
        fins = []
        enregistre = []
        backend.beta_status = lambda: etat
        backend._simple_progress = lambda pct, texte, etape="": progres.append(
            (pct, etape)
        )
        backend._simple_done = lambda ok, titre, message, action="": fins.append(
            (ok, titre, message, action)
        )
        backend.health_save_env = lambda valeurs: enregistre.append(valeurs) or {}
        backend._action_upload_files_worker = lambda: ordre.append("fichiers")
        backend._audit_worker = lambda: ordre.append("audit")
        backend._install_worker = lambda: ordre.append("install")
        backend._update_worker = lambda: ordre.append("update")
        backend._run_operation_via_core = lambda operation: ordre.append("restart")
        return backend, ordre, progres, fins, enregistre

    def test_ordre_impose_install(self):
        backend, ordre, progres, fins, enregistre = self._worker(
            self._etat(stable_installed=False, beta_installed=False)
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "install"])
        self.assertEqual(
            enregistre,
            [{"FABSUITE_EXPOSITION": "local", "FABSUITE_OIDC_ENABLED": "0"}],
        )
        self.assertEqual(progres[0][1], "choix")
        self.assertEqual(progres[-1], (100, "fin"))
        self.assertTrue(fins[-1][0])
        self.assertIn("installée", fins[-1][2])

    def test_ordre_impose_update(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(stable_ahead=3)
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "update"])
        self.assertIn("à jour", fins[-1][2])

    def test_a_jour_avec_choix_change_redemarre(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(), env_avant="FABSUITE_EXPOSITION='local'\n"
        )
        backend._simple_install_update_worker("domaine", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "restart"])
        self.assertIn("appliqués", fins[-1][2])

    def test_a_jour_sans_changement_ne_redemarre_pas(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(self._etat())
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit"])
        self.assertIn("déjà à jour", fins[-1][2])

    def test_https_local_enregistre_l_hote_et_active_le_certificat(self):
        backend, _ordre, _progres, fins, enregistre = self._worker(self._etat())
        appels = []
        backend._registration_host_for_server = lambda: "192.168.1.50"
        backend._simple_enable_https_local = lambda: appels.append("tls") or (
            "Le certificat est prêt.",
            "",
        )
        backend._simple_install_update_worker("https-local", "local")
        self.assertEqual(appels, ["tls"])
        valeurs = enregistre[0]
        self.assertEqual(valeurs["FABSUITE_EXPOSITION"], "https-local")
        self.assertEqual(valeurs["TLS_HOST"], "192.168.1.50")
        self.assertEqual(valeurs["FABSUITE_DOMAINE"], "")
        self.assertIn("certificat", fins[-1][2].lower())

    def test_retour_http_arrete_caddy(self):
        backend, _ordre, _progres, _fins, _enregistre = self._worker(
            self._etat(), env_avant="FABSUITE_EXPOSITION='https-local'\n"
        )
        appels = []
        backend._run_helper_action_capture = lambda action, **options: (
            appels.append(action) or (0, "")
        )
        backend._simple_install_update_worker("local", "local")
        self.assertIn("disable-https-local", appels)

    def test_echec_droits_en_une_phrase(self):
        backend, _ordre, _progres, fins, _enregistre = self._worker(self._etat())

        def refus():
            raise RuntimeError("sudo: a password is required")

        backend._audit_worker = refus
        with self.assertRaises(RuntimeError):
            backend._simple_install_update_worker("local", "local")
        ok, titre, message, action = fins[-1]
        self.assertFalse(ok)
        self.assertIn("droits", message)
        self.assertIn("mot de passe administrateur", action)

    def test_echec_connexion_en_une_phrase(self):
        backend, _ordre, _progres, fins, _enregistre = self._worker(self._etat())

        def coupe():
            raise fabsuite_ssh_gui.ConnexionSSHPerdue("coupure")

        backend._action_upload_files_worker = coupe
        with self.assertRaises(Exception):
            backend._simple_install_update_worker("local", "local")
        ok, _titre, message, action = fins[-1]
        self.assertFalse(ok)
        self.assertIn("coupée", message)
        self.assertIn("reconnecte-toi", action)

    def test_classement_des_echecs(self):
        classer = fabsuite_ssh_gui.FabSuiteBackend._simple_failure
        self.assertIn("sauvegarde", classer(RuntimeError("snapshot invalide"))[0])
        self.assertIn("données", classer(RuntimeError("chemin data invalide"))[0])
        self.assertIn("Une étape", classer(RuntimeError("code 7"))[0])


if __name__ == "__main__":
    unittest.main()
