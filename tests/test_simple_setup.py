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
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
        self.assertEqual(connexions, ["sso", "local"])
        self.assertIn("checked", bloc.split('value="local-only"', 1)[1][:40])
        self.assertIn("checked", bloc.split('value="sso"', 1)[1][:40])
        self.assertIn("Un compte pour tout le monde", html_module.unescape(bloc))
        self.assertIn("4. Ce que le bouton", html_module.unescape(bloc))
        self.assertIn("2. Comment la suite est-elle jointe", html_module.unescape(bloc))
        self.assertIn("3. Comment se connecter", html_module.unescape(bloc))
        for identifiant in (
            "simpleCanalStable",
            "simpleCanalBeta",
            "simpleTargetReminder",
            "simpleDomaine",
            "simpleSwitchButton",
        ):
            self.assertIn(identifiant, self.html)
        self.assertLess(
            self.html.index('id="simpleCanalStable"'),
            self.html.index('id="simpleSetup"'),
        )
        for ligne in ("Service de connexion", "Applications branchées", "Premier compte"):
            self.assertIn(ligne, html_module.unescape(bloc))

    def test_phrases_simples_et_sans_jargon(self):
        bloc = self._bloc()
        texte = " ".join(html_module.unescape(bloc).split())
        self.assertIn("Les autres postes du FabLab y accèdent", texte)
        self.assertIn("Le mot de passe circule en clair", texte)
        self.assertIn("le trafic est chiffré", texte)
        self.assertIn("nom de domaine", texte)
        self.assertIn("Compte admin local", texte)
        self.assertIn("issue de secours", texte)
        self.assertIn("Un compte pour tout le monde", texte)
        self.assertNotIn("reverse proxy", texte.lower())
        self.assertNotIn("auto-signé", texte.lower())
        # Mode simple : aucun jargon technique dans le texte visible.
        for mot in ("SSO", "Keycloak", "realm", "issuer", "client secret"):
            self.assertNotIn(mot, bloc)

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
        self.assertIn("interface v2.74", self.html)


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
        self.assertEqual(etat["bouton"]["texte"], "\u2B07 Installer la suite")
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

    def test_compte_unique_reste_disponible_meme_sans_keycloak(self):
        etat = self.mesures["rienInstalle"]
        self.assertFalse(etat["ssoDisabled"])
        self.assertIn("Une seule connexion", etat["ssoTexte"])
        self.assertIn("compte admin local", etat["ssoTexte"].lower())
        self.assertNotIn("SSO", etat["ssoTexte"])

    def test_compte_unique_choisi_propose_de_preparer(self):
        etat = self.mesures["ssoDisponible"]
        self.assertFalse(etat["ssoDisabled"])
        self.assertIn("Une seule connexion", etat["ssoTexte"])
        self.assertEqual(self.mesures["ssoChoisi"]["choix"]["connexion"], "sso")
        self.assertEqual(
            self.mesures["ssoChoisi"]["bouton"]["texte"],
            "Appliquer à la stable",
        )

    def test_compte_unique_pret_affiche_les_trois_coches(self):
        etat = self.mesures["compteUniquePret"]
        self.assertEqual(etat["choix"]["connexion"], "sso")
        self.assertEqual(etat["bouton"]["texte"], "\u2713 Tout est prêt")
        self.assertTrue(etat["bouton"]["disabled"])
        self.assertEqual(
            etat["readiness"],
            [
                {"ico": "\u2713", "etat": "prêt"},
                {"ico": "\u2713", "etat": "branchées"},
                {"ico": "\u2713", "etat": "prêt"},
            ],
        )

    def test_serveur_neuf_propose_le_bouton_unique(self):
        etat = self.mesures["compteUniqueASso"]
        self.assertEqual(etat["choix"]["connexion"], "sso")
        self.assertEqual(etat["bouton"]["texte"], "\u2B07 Installer la suite")
        self.assertFalse(etat["bouton"]["disabled"])
        self.assertEqual(
            [ligne["ico"] for ligne in etat["readiness"]],
            ["\u25CB", "\u25CB", "\u25CB"],
        )

    def test_resultat_montre_le_premier_compte_une_seule_fois(self):
        compte = self.mesures["compteResultat"]
        self.assertEqual(compte["utilisateur"], "Identifiant : admin")
        self.assertIn("une seule fois", compte["alerte"])
        self.assertEqual(compte["motDePasse"], "Secret42")
        self.assertEqual(compte["bouton"], "Copier")

    def test_changer_un_choix_propose_appliquer(self):
        etat = self.mesures["choixModifie"]
        self.assertEqual(etat["bouton"]["texte"], "Appliquer à la stable")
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
        self.assertEqual(
            self.mesures["appel"], ["https-local", "local", "stable", ""]
        )

    def test_parcours_local_beta_sans_domaine(self):
        local = self.mesures["localBeta"]
        self.assertEqual(local["exposition"], "local")
        self.assertEqual(local["connexion"], "local")
        self.assertFalse(local["domaineVisible"])
        self.assertEqual(local["domaine"], "")
        self.assertIn("BÊTA", local["rappel"])
        self.assertTrue(local["adresses"])
        for url in local["adresses"]:
            self.assertTrue(url.startswith("http://"), local["adresses"])
            self.assertNotIn("mawheart", url)
        self.assertIn("fabhome.beta.mawheart.fr", local["apercuDomaine"])
        self.assertEqual(
            self.mesures["appelLocalBeta"], ["local", "local", "beta", ""]
        )

    def test_choix_beta_rappel_cible_et_domaine(self):
        etat = self.mesures["canalBeta"]
        self.assertEqual(etat["choix"], "beta")
        self.assertIn("BÊTA", etat["rappel"])
        self.assertEqual(etat["bouton"]["texte"], "Appliquer à la bêta")
        self.assertIn("fabhome.beta.mawheart.fr", etat["apercu"])
        self.assertTrue(etat["apercu"].count("beta.mawheart.fr") >= 5)
        self.assertTrue(etat["basculeVisible"])
        self.assertEqual(etat["basculeBouton"], "Basculer sur la bêta")

    def test_appel_eel_envoie_le_canal_et_le_domaine(self):
        self.assertEqual(
            self.mesures["appelBeta"],
            ["domaine", "local", "beta", "beta.mawheart.fr"],
        )

    def test_bascule_envoie_le_canal(self):
        self.assertEqual(self.mesures["bascule"]["appel"], ["beta"])

    def test_bascule_montre_les_changements_avant_confirmation(self):
        bascule = self.mesures["bascule"]
        self.assertTrue(bascule["apercuAppele"])
        self.assertLess(bascule["ordre"][0], bascule["ordre"][1])
        corps = bascule["corps"]
        self.assertIn("Ce qui change", corps)
        self.assertIn("FabHome : 1.2.0 → 1.3.0", corps)
        self.assertIn("Bases de données", corps)
        self.assertIn("Compatible", corps)
        self.assertIn("Sauvegarde", corps)
        self.assertIn("Basculer sur la bêta ?", corps)

    def test_apercu_js_annonce_les_ecarts_et_propose_la_fusion(self):
        texte = self.mesures["basculeDonnees"]
        self.assertIn("Écarts de données :", texte)
        self.assertIn(
            "1 humain de plus dans la stable (annuaire, Annuaire)", texte
        )
        self.assertIn(
            "6 paramètres de plus dans la stable (tableau de bord, FabBoard)",
            texte,
        )
        self.assertIn(
            "425 fiches de logiciels de plus dans la stable "
            "(inventaire, FabInventory)",
            texte,
        )
        self.assertIn("Deux choix sont possibles", texte)
        self.assertIn("Garder les données de la source", texte)
        self.assertIn("Fusionner les deux données", texte)
        self.assertIn("Revenir à la stable ?", texte)

    def test_apercu_js_choix_fusion_explicite_envoie_le_choix(self):
        fusion = self.mesures["basculeFusion"]
        self.assertEqual(fusion["appel"], ["beta", True])
        self.assertEqual(fusion["boutonSource"], "Garder les données de la source")
        self.assertEqual(fusion["boutonFusion"], "Fusionner les deux données")
        self.assertIn("1 humain de plus dans la stable", fusion["corps"])
        self.assertTrue(fusion["apercuAppele"])
        self.assertFalse(fusion["sansChoixAppele"])

    def test_apercu_js_affiche_l_espace_disque_chiffre(self):
        texte = self.mesures["basculeDonnees"]
        self.assertIn("Espace disque : 25,0 Mo à copier", texte)
        self.assertIn("12,0 Go libres", texte)

    def test_bascule_refusee_par_le_controle_n_appelle_pas_la_bascule(self):
        refus = self.mesures["basculeRefusee"]
        self.assertFalse(refus["basculeAppelee"])
        self.assertIn("widgets_disponibles", refus["resultat"])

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

    def test_raccourci_mauvais_canal_propose_reparation(self):
        etat = self.mesures["raccourciAReparer"]
        self.assertTrue(etat["visible"])
        self.assertEqual(etat["bouton"], "Réparer le raccourci")
        self.assertIn("canal", etat["texte"])

    def test_verification_canal_affiche_les_ecarts(self):
        etat = self.mesures["canalVerifie"]
        self.assertTrue(etat["visible"])
        self.assertIn("bêta", etat["titre"])
        self.assertIn("raccourci du Bureau", etat["lignes"])
        self.assertNotIn("cache du lanceur", etat["lignes"])
        self.assertTrue(etat["boutonRaccourci"])
        self.assertTrue(etat["boutonHelperCache"])

    def test_plus_de_bouton_reparer_le_cache(self):
        html = HTML.read_text(encoding="utf-8")
        js = JS.read_text(encoding="utf-8")
        self.assertNotIn("simpleCacheRepair", html)
        self.assertNotIn("channelCheckRepairCache", html)
        self.assertNotIn("R&eacute;parer le cache", html)
        self.assertNotIn("repair_launcher_cache", js)
        self.assertNotIn("cache du lanceur", js)

    def test_reparation_raccourci_affiche_le_resultat(self):
        etat = self.mesures["canalRepare"]
        self.assertIn("suit le canal installé", etat["titre"])
        self.assertIn("raccourci du Bureau est réparé", etat["resultat"])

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
        # Dossier des scripts d'installation (env + uploads), distinct du
        # dossier installe (~/fablab-suite) lu dans beta_status().
        backend._resolve_remote_dir = lambda: "/home/fablab/fabsuite-installer"
        backend._read_remote_text = lambda chemin: env
        backend._exec_remote_capture = lambda commande, timeout_sec=20, log_output=False: (
            0,
            "abc1234",
        )
        backend._simple_verifier_maj = lambda *args, **kwargs: {
            "ok": True,
            "titre": "Vérification réussie",
            "message": "",
            "details": [],
            "action": "",
        }
        backend.keycloak_state = lambda: {
            "ok": True,
            "etat": "arrete",
            "installe": False,
            "mode": "local",
            "message": "",
            "issuer": "",
            "issuer_local": "",
            "shared_username": "admin",
        }
        return backend

    def _etat(self, **valeurs):
        etat = {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": True,
            "beta_containers": 0,
            "beta_dir": "/home/fablab/fablab-suite-beta",
            "stable_dir": "/home/fablab/fablab-suite",
            "stable_commit": "0f0fa3d",
            "beta_commit": "0f0fa3d",
            "stable_local_seulement": 0,
            "beta_local_seulement": 0,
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

    def test_plan_compare_le_stable_meme_si_la_beta_tourne(self):
        # L'etat « installe » ne vient jamais de la beta : il vient du dossier
        # de la suite, et la version disponible du canal de ce dossier.
        backend = self._backend()
        backend.beta_status = lambda: self._etat(
            beta_containers=5,
            beta_commit="8b4a2c0",
            stable_commit="e924639",
        )
        plan = backend.simple_plan("stable")
        self.assertEqual(plan["installed_channel"], "stable")
        self.assertEqual(plan["installed_commit"], "e924639")
        self.assertTrue(plan["update_available"])
        self.assertTrue(plan["state_mismatch"])
        self.assertIn("ne correspond pas au dossier installé", plan["state_mismatch_message"])
        self.assertIn("8b4a2c0", plan["state_mismatch_message"])
        self.assertIn("e924639", plan["state_mismatch_message"])

    def test_plan_sans_desaccord_quand_les_deux_canaux_sont_identiques(self):
        backend = self._backend()
        backend.beta_status = lambda: self._etat(
            beta_containers=5,
            beta_commit="abc1234",
            stable_commit="abc1234",
        )
        plan = backend.simple_plan()
        self.assertFalse(plan["update_available"])
        self.assertFalse(plan["state_mismatch"])
        self.assertEqual(plan["state_mismatch_message"], "")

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
        backend.keycloak_state = lambda: {
            "ok": True,
            "etat": "pret",
            "installe": True,
            "mode": "local",
            "issuer_local": "http://192.168.1.50:8080/realms/fabsuite",
            "shared_username": "admin",
            "message": "",
        }
        plan = backend.simple_plan()
        self.assertTrue(plan["sso_available"])
        self.assertEqual(plan["connexion"], "sso")
        self.assertEqual(plan["exposition"], "domaine")
        self.assertTrue(plan["keycloak_ready"])
        self.assertTrue(plan["apps_connected"])
        self.assertTrue(plan["first_account_ready"])
        self.assertEqual(plan["first_account_username"], "admin")

    def test_plan_serveur_neuf_suggere_le_compte_unique(self):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend.beta_status = lambda: self._etat(
            stable_installed=False, beta_installed=False
        )
        plan = backend.simple_plan()
        self.assertEqual(plan["connexion"], "local")
        self.assertEqual(plan["connexion_suggeree"], "sso")
        self.assertFalse(plan["keycloak_ready"])
        self.assertFalse(plan["apps_connected"])
        self.assertFalse(plan["first_account_ready"])

    def test_plan_serveur_existant_sans_oidc_suggere_le_compte_local(self):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend.beta_status = lambda: self._etat()
        plan = backend.simple_plan()
        self.assertEqual(plan["connexion_suggeree"], "local")

    def test_plan_service_pret_mais_applications_non_branchees(self):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend.beta_status = lambda: self._etat()
        backend.keycloak_state = lambda: {
            "ok": True,
            "etat": "pret",
            "installe": True,
            "mode": "local",
            "issuer_local": "http://192.168.1.50:8080/realms/fabsuite",
            "shared_username": "admin",
            "message": "",
        }
        plan = backend.simple_plan()
        self.assertTrue(plan["keycloak_ready"])
        self.assertFalse(plan["apps_connected"])
        self.assertTrue(plan["first_account_ready"])
        self.assertEqual(plan["connexion_suggeree"], "local")

    def test_plan_compare_la_version_dans_le_dossier_installe(self):
        backend = self._backend()
        commandes = []
        backend.beta_status = lambda: self._etat(stable_commit="abc1234")

        def capturer(commande, timeout_sec=20, log_output=False):
            commandes.append(commande)
            return 0, "abc1234"

        backend._exec_remote_capture = capturer
        plan = backend.simple_plan()
        self.assertFalse(plan["update_available"])
        self.assertTrue(
            any("cd /home/fablab/fablab-suite " in cmd for cmd in commandes),
            commandes,
        )
        for cmd in commandes:
            self.assertNotIn("fabsuite-installer", cmd)

    def test_plan_dossier_installe_vide_ne_lance_pas_commande(self):
        backend = self._backend()
        commandes = []
        backend.beta_status = lambda: self._etat(stable_dir="")

        def capturer(commande, timeout_sec=20, log_output=False):
            commandes.append(commande)
            return 0, "abc1234"

        backend._exec_remote_capture = capturer
        plan = backend.simple_plan()
        self.assertFalse(plan["update_available"])
        self.assertIn("dossier", plan["remote_error"].lower())
        self.assertEqual(commandes, [])

    def test_plan_refuse_le_mode_local(self):
        backend = self._backend()
        backend._is_local_mode = lambda: True
        self.assertIn("error", backend.simple_plan())

    def test_compte_unique_accepte_meme_sans_keycloak(self):
        backend = self._backend()
        backend.state["host"] = "192.168.1.50"
        backend.beta_status = lambda: self._etat()
        lance = []
        backend._run_async = lambda label, cible: lance.append(label)
        resultat = backend.simple_install_update("local", "sso")
        self.assertTrue(resultat["started"])
        self.assertEqual(lance, ["Installer / mettre à jour"])

    def test_domaine_sans_nom_refuse_avec_action(self):
        backend = self._backend()
        resultat = backend.simple_install_update("domaine", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("domaine", resultat["titre"].lower())
        self.assertIn("domaine", resultat["action"].lower())

    def test_exposition_inconnue_refusee(self):
        backend = self._backend()
        resultat = backend.simple_install_update("autre", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("Choix incomplet", resultat["titre"])

    def test_un_seul_geste_lance_le_worker(self):
        backend = self._backend()
        backend.state["host"] = "192.168.1.50"
        backend.beta_status = lambda: self._etat()
        lance = []
        backend._run_async = lambda label, cible: lance.append(label)
        resultat = backend.simple_install_update("local", "local")
        self.assertTrue(resultat["started"])
        self.assertEqual(lance, ["Installer / mettre à jour"])

    def _verif(self, **valeurs):
        verif = {
            "branche": "main",
            "ecart": 0,
            "installe_commit": "0f0fa3d",
            "installe_date": "2026-12-08",
            "disponible_commit": "0f0fa3d",
            "disponible_date": "2026-12-08",
            "erreur": "",
        }
        verif.update(valeurs)
        return verif

    def _worker(
        self,
        etat,
        env_avant="FABSUITE_EXPOSITION='local'\nFABSUITE_OIDC_ENABLED='0'\n",
        verif=None,
    ):
        backend = self._backend(env_avant)
        ordre = []
        progres = []
        fins = []
        enregistre = []
        backend.beta_status = lambda: etat
        backend._simple_progress = lambda pct, texte, etape="": progres.append(
            (pct, etape)
        )
        backend._simple_done = lambda ok, titre, message, action="", compte=None: fins.append(
            (ok, titre, message, action, compte)
        )
        backend.health_save_env = lambda valeurs: enregistre.append(valeurs) or {}
        backend._action_upload_files_worker = lambda: ordre.append("fichiers")
        backend._audit_worker = lambda: ordre.append("audit")
        backend._install_worker = lambda: ordre.append("install")
        backend._update_worker = lambda: ordre.append("update")
        backend._run_operation_via_core = lambda operation: ordre.append("restart")
        backend._simple_restarts = ordre
        backend.verifications = []
        backend.journaux = []
        backend._log = lambda texte: backend.journaux.append(texte)
        backend._install_beta_worker = lambda *a, **k: ordre.append("beta")
        backend._ecart_avec_origine = lambda dossier, branche: (
            backend.verifications.append((dossier, branche))
            or self._verif(**(verif or {}))
        )
        return backend, ordre, progres, fins, enregistre

    def test_ordre_impose_install(self):
        backend, ordre, progres, fins, enregistre = self._worker(
            self._etat(stable_installed=False, beta_installed=False)
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "install"])
        self.assertEqual(
            enregistre,
            [
                {
                    "FABSUITE_EXPOSITION": "local",
                    "FABSUITE_OIDC_ENABLED": "0",
                    "FABSUITE_DOMAINE": "",
                    "FABSUITE_LOCAL_IP": "",
                }
            ],
        )
        self.assertEqual(progres[0][1], "choix")
        self.assertEqual(progres[-1], (100, "fin"))
        self.assertTrue(fins[-1][0])
        self.assertIn("installée", fins[-1][2])

    def test_ordre_impose_update(self):
        backend, ordre, progres, fins, _enregistre = self._worker(
            self._etat(), verif={"ecart": 3}
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "update"])
        self.assertEqual(
            [etape for _pct, etape in progres],
            ["choix", "fichiers", "audit", "version", "suite", "verification", "fin"],
        )
        self.assertIn("mise à jour", fins[-1][2])
        self.assertNotIn("déjà à jour", fins[-1][2])
        self.assertIn("installé le 2026-12-08 (0f0fa3d)", fins[-1][2])
        self.assertIn("disponible le 2026-12-08 (0f0fa3d)", fins[-1][2])

    def test_echec_verification_apres_maj_affiche_le_detail(self):
        backend, _ordre, _progres, fins, _enregistre = self._worker(
            self._etat(), verif={"ecart": 3}
        )
        backend._simple_verifier_maj = lambda *args, **kwargs: {
            "ok": False,
            "titre": "Vérification après mise à jour en échec",
            "message": "La vérification après mise à jour a trouvé 1 problème(s).",
            "details": ["FabHome : version servie 1.0.0 au lieu de 2.0.0"],
            "action": "Corrige puis relance.",
        }
        backend._simple_install_update_worker("local", "local")
        self.assertFalse(fins[-1][0])
        self.assertIn("Vérification après mise à jour en échec", fins[-1][1])
        self.assertIn("FabHome : version servie 1.0.0 au lieu de 2.0.0", fins[-1][2])
        self.assertIn("update", ordre := _ordre)

    def test_version_lue_sur_le_stable_avec_sa_branche(self):
        backend, _ordre, _progres, _fins, _enregistre = self._worker(
            self._etat(), env_avant="FABSUITE_EXPOSITION='local'\nGIT_BRANCH=main\n"
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(
            backend.verifications,
            [("/home/fablab/fablab-suite", "main")],
        )

    def test_a_jour_sur_le_stable_regarde_le_bon_dossier(self):
        backend, _ordre, _progres, _fins, _enregistre = self._worker(self._etat())
        backend._simple_install_update_worker("local", "local")
        # Sans GIT_BRANCH dans l'environnement, la branche stable est main.
        self.assertEqual(backend.verifications[0][1], "main")
        self.assertEqual(
            backend.verifications[0][0], "/home/fablab/fablab-suite"
        )
        self.assertNotEqual(
            backend.verifications[0][0], backend._resolve_remote_dir()
        )

    def test_dossier_installe_vide_journalise_une_erreur_lisible(self):
        backend, ordre, _progres, _fins, _enregistre = self._worker(
            self._etat(stable_dir="")
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(backend.verifications, [])
        self.assertIn("update", ordre)
        self.assertTrue(
            any("dossier" in ligne.lower() for ligne in backend.journaux),
            backend.journaux,
        )

    def test_a_jour_montre_les_deux_reperes(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(),
            verif={
                "ecart": 0,
                "installe_date": "2026-12-08",
                "installe_commit": "0f0fa3d",
                "disponible_date": "2026-12-08",
                "disponible_commit": "0f0fa3d",
            },
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit"])
        message = fins[-1][2]
        self.assertIn("déjà à jour", message)
        self.assertIn("Installé le 2026-12-08 (0f0fa3d)", message)
        self.assertIn("disponible le 2026-12-08 (0f0fa3d)", message)

    def test_fetch_en_echec_ne_dit_jamais_a_jour(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(),
            verif={
                "ecart": None,
                "disponible_commit": "",
                "disponible_date": "",
                "erreur": "Le dépôt n'a pas pu être interrogé (réseau absent).",
            },
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit", "update"])
        message = fins[-1][2]
        self.assertNotIn("déjà à jour", message)
        self.assertIn("mise à jour", message)
        self.assertTrue(
            any("réseau absent" in ligne for ligne in backend.journaux),
            backend.journaux,
        )

    def test_a_jour_quand_le_fetch_repond_zero(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(), verif={"ecart": 0}
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit"])
        self.assertIn("déjà à jour", fins[-1][2])

    def test_beta_seule_met_a_jour_la_beta_avec_origin_beta(self):
        backend, ordre, _progres, _fins, _enregistre = self._worker(
            self._etat(
                stable_installed=False,
                beta_installed=True,
                beta_containers=5,
            ),
            verif={"ecart": 2, "branche": "beta"},
        )
        backend._simple_install_update_worker("local", "local")
        self.assertIn("beta", ordre)
        self.assertEqual(
            backend.verifications,
            [("/home/fablab/fablab-suite-beta", "beta")],
        )

    def test_beta_qui_tourne_ne_cache_pas_un_stable_en_retard(self):
        # Cas reel du 14/12 : la beta tourne (8b4a2c0), le stable est reste au
        # 12/12 (e924639). Le bouton « Mettre à jour la suite » comparait la
        # beta au canal beta et repondait « la suite est deja a jour ».
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(
                beta_containers=5,
                beta_commit="8b4a2c0",
                stable_commit="e924639",
            ),
            verif={
                "branche": "main",
                "ecart": 2,
                "installe_commit": "e924639",
                "installe_date": "2026-12-12",
                "disponible_commit": "2562fe1",
                "disponible_date": "2026-12-14",
            },
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(
            backend.verifications,
            [("/home/fablab/fablab-suite", "main")],
        )
        self.assertIn("update", ordre)
        self.assertNotIn("beta", ordre)
        message = fins[-1][2]
        self.assertNotIn("déjà à jour", message)
        self.assertIn("mise à jour", message)
        self.assertIn("installé le 2026-12-12 (e924639)", message)
        self.assertIn("8b4a2c0", message)

    def test_a_jour_nomme_la_beta_qui_differe_du_stable(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(
            self._etat(
                beta_containers=5,
                beta_commit="8b4a2c0",
                stable_commit="e924639",
            ),
            verif={
                "ecart": 0,
                "installe_commit": "e924639",
                "installe_date": "2026-12-12",
                "disponible_commit": "e924639",
                "disponible_date": "2026-12-12",
            },
        )
        backend._simple_install_update_worker("local", "local")
        self.assertEqual(ordre, ["fichiers", "audit"])
        message = fins[-1][2]
        self.assertIn("déjà à jour", message)
        self.assertIn("8b4a2c0", message)
        self.assertIn("e924639", message)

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
        ok, titre, message, action, _compte = fins[-1]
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
        ok, _titre, message, action, _compte = fins[-1]
        self.assertFalse(ok)
        self.assertIn("coupée", message)
        self.assertIn("reconnecte-toi", action)

    def _prep_backend(self, etats, reponses):
        backend = self._backend("FABSUITE_OIDC_ENABLED='0'\n")
        backend._health_env_path = lambda dossier: "/home/fablab/fablab-suite/.env"
        etat_iter = iter(etats)
        backend.keycloak_state = lambda: next(etat_iter)
        actions = []
        courant = {"env": "FABSUITE_OIDC_ENABLED='0'\n"}

        def action(nom, params=None):
            actions.append((nom, params))
            rep = reponses.get(nom, {"ok": True})
            if nom == "app_env" and rep.get("ok"):
                courant["env"] = (
                    "FABSUITE_OIDC_ENABLED='1'\n"
                    + "".join(
                        f"{cle}='valeur'\n"
                        for cle in fabsuite_health.OIDC_REQUIRED
                    )
                )
            return rep

        backend.keycloak_action = action
        backend._read_remote_text = lambda chemin: courant["env"]
        backend._simple_progress = lambda pct, texte, etape="": None
        journaux = []
        backend._log = journaux.append
        ordre = []
        backend._run_operation_via_core = lambda operation: ordre.append(
            operation
        )
        return backend, actions, ordre, journaux

    def test_compte_unique_installe_branche_et_donne_le_mot_de_passe(self):
        etats = [
            {
                "ok": True,
                "etat": "arrete",
                "installe": False,
                "mode": "local",
                "shared_username": "admin",
            },
            {
                "ok": True,
                "etat": "pret",
                "installe": True,
                "mode": "local",
                "issuer_local": "http://192.168.1.50:8080/realms/fabsuite",
                "shared_username": "admin",
            },
        ]
        backend, actions, ordre, journaux = self._prep_backend(
            etats, {"install": {"ok": True, "password": "Secret42"}}
        )
        resultat = backend._simple_preparer_connexion()
        self.assertEqual([nom for nom, _ in actions], ["install", "app_env"])
        params = actions[1][1]
        self.assertEqual(
            params["issuer"], "http://192.168.1.50:8080/realms/fabsuite"
        )
        self.assertEqual(
            params["apps"],
            ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
        )
        self.assertEqual(ordre, [fabsuite_ssh_gui.Operation.RESTART])
        self.assertEqual(resultat["compte"]["utilisateur"], "admin")
        self.assertEqual(resultat["compte"]["mot_de_passe"], "Secret42")
        self.assertTrue(resultat["compte"]["nouveau"])
        self.assertIn("une seule fois", resultat["resume"])
        self.assertNotIn("Secret42", " ".join(journaux))

    def test_compte_unique_avec_domaine_public_choisit_emetteur_public(self):
        etats = [
            {
                "ok": True,
                "etat": "pret",
                "installe": True,
                "mode": "local",
                "issuer": "https://keycloak.mawheart.fr/realms/fabsuite",
                "issuer_local": "http://192.168.1.50:8080/realms/fabsuite",
                "hostname_public": "https://keycloak.mawheart.fr",
                "shared_username": "admin",
            }
        ]
        backend, actions, _ordre, _journaux = self._prep_backend(etats, {})
        backend._simple_preparer_connexion()
        self.assertEqual([nom for nom, _ in actions], ["app_env"])
        self.assertEqual(
            actions[0][1]["issuer"],
            "https://keycloak.mawheart.fr/realms/fabsuite",
        )

    def test_compte_unique_reutilise_le_compte_existant(self):
        etats = [
            {
                "ok": True,
                "etat": "pret",
                "installe": True,
                "mode": "local",
                "issuer": "http://192.168.1.50:8080/realms/fabsuite",
                "shared_username": "admin",
            }
        ]
        backend, actions, ordre, _journaux = self._prep_backend(etats, {})
        resultat = backend._simple_preparer_connexion()
        self.assertEqual([nom for nom, _ in actions], ["app_env"])
        self.assertEqual(ordre, [fabsuite_ssh_gui.Operation.RESTART])
        self.assertEqual(resultat["compte"], {"utilisateur": "admin", "nouveau": False})
        self.assertNotIn("mot_de_passe", resultat["compte"])
        self.assertIn("compte existant est conservé", resultat["resume"])

    def test_compte_unique_demarre_un_service_arrete(self):
        etats = [
            {
                "ok": True,
                "etat": "arrete",
                "installe": True,
                "mode": "local",
                "shared_username": "admin",
            },
            {
                "ok": True,
                "etat": "pret",
                "installe": True,
                "mode": "local",
                "issuer_local": "http://192.168.1.50:8080/realms/fabsuite",
                "shared_username": "admin",
            },
        ]
        backend, actions, _ordre, _journaux = self._prep_backend(etats, {})
        backend._simple_preparer_connexion()
        self.assertEqual(actions[0][0], "start")

    def test_compte_unique_en_echec_dit_quoi_faire_sans_jargon(self):
        etats = [
            {
                "ok": True,
                "etat": "arrete",
                "installe": False,
                "mode": "local",
                "shared_username": "admin",
            }
        ]
        backend, _actions, ordre, journaux = self._prep_backend(
            etats, {"install": {"ok": False, "error": "docker compose failed"}}
        )
        with self.assertRaises(RuntimeError) as contexte:
            backend._simple_preparer_connexion()
        message, action = fabsuite_ssh_gui.FabSuiteBackend._simple_failure(
            contexte.exception
        )
        self.assertIn("service de connexion", message.lower())
        self.assertNotIn("docker", message.lower())
        self.assertNotIn("keycloak", message.lower())
        self.assertIn("compte admin local", action)
        self.assertIn("vue Connexion", action)
        self.assertEqual(ordre, [])
        self.assertTrue(any("docker compose failed" in ligne for ligne in journaux))

    def test_bouton_unique_en_mode_compte_unique_enchaine_tout(self):
        backend, ordre, _progres, fins, _enregistre = self._worker(self._etat())
        backend._simple_preparer_connexion = lambda: (
            ordre.append("connexion")
            or {
                "resume": "La connexion est prête : les cinq applications partagent le compte « admin ».",
                "compte": {
                    "utilisateur": "admin",
                    "mot_de_passe": "Secret42",
                    "nouveau": True,
                },
            }
        )
        backend._simple_install_update_worker("local", "sso")
        self.assertEqual(ordre, ["fichiers", "audit", "connexion"])
        ok, _titre, message, _action, compte = fins[-1]
        self.assertTrue(ok)
        self.assertIn("connexion est prête", message)
        self.assertEqual(compte["mot_de_passe"], "Secret42")
        self.assertNotIn("Secret42", message)

    def test_classement_des_echecs(self):
        classer = fabsuite_ssh_gui.FabSuiteBackend._simple_failure
        self.assertIn("sauvegarde", classer(RuntimeError("snapshot invalide"))[0])
        self.assertIn("données", classer(RuntimeError("chemin data invalide"))[0])
        self.assertIn("Une étape", classer(RuntimeError("code 7"))[0])
        self.assertIn(
            "service de connexion",
            classer(RuntimeError("Le service de connexion n'est pas prêt."))[0].lower(),
        )

    def test_delai_depasse_dit_quoi_faire_sans_jargon(self):
        classer = fabsuite_ssh_gui.FabSuiteBackend._simple_failure
        message, action = classer(
            fabsuite_ssh_gui.DelaiDepasse(1800)
        )
        self.assertIn("délai", message.lower())
        self.assertIn("arrêtée", message)
        self.assertIn("Relance l'action", action)
        self.assertIn("répare la bascule", action)
        self.assertNotIn("timeout", message.lower())

    def test_progression_bascule_met_a_jour_la_barre(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        recus = []
        backend._simple_progress = lambda pct, texte, etape="": recus.append(
            (pct, texte, etape)
        )
        backend._maj_progression_bascule(
            "[bascule] progression: 55|copie|Copie des données…\n"
            "[bascule] autre ligne\n"
            "[bascule] progression: 80|verification|Vérification…\n"
        )
        self.assertEqual(
            recus,
            [
                (55, "Copie des données…", "copie"),
                (80, "Vérification…", "verification"),
            ],
        )

    def test_commande_distante_encadree_par_timeout(self):
        commande = fabsuite_ssh_gui.FabSuiteBackend._commande_avec_delai(
            "echo ok", 1800
        )
        self.assertTrue(commande.startswith("timeout --signal=TERM"))
        self.assertIn("bash -lc 'echo ok'", commande)

    def _backend_bascule(self, captures, reponses):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh"}
        backend._action_running = False
        backend._require_connection = lambda: None
        backend._exec_remote_simple = lambda commande: "/home/fablab\n"
        backend._beta_remote_script = lambda: "/home/fablab/fabsuite-installer/fabsuite_beta.sh"
        backend._ensure_remote_helper_ready = lambda: "/home/fablab/fabsuite-installer"
        backend._upload_bascule_modules = lambda remote_dir: captures.append(
            ("upload", remote_dir)
        )
        backend._simple_env_path = lambda canal, etat: (
            f"/home/fablab/fablab-suite{'-beta' if canal == 'beta' else ''}/.env"
        )
        backend._mot_de_passe_sudo = lambda: ("", "")
        backend._docker_distant = lambda commande: commande
        backend.simple_plan = lambda cible: {"addresses": []}
        backend._simple_progress = lambda *a, **k: None
        backend.fins = []
        backend._simple_done = lambda ok, titre, message, action="", compte=None: (
            backend.fins.append((ok, titre, message, action))
        )
        backend._log = lambda texte: None

        def executer(commande, timeout_sec=20, log_output=False, **kwargs):
            captures.append(("cmd", commande, timeout_sec))
            if len(reponses) > 1:
                return reponses.pop(0)
            return reponses[0]

        backend._exec_remote_capture = executer
        return backend

    def test_worker_repare_une_bascule_interrompue_avant_de_relire_canal(self):
        etat = self._etat(active_channel="stable")
        captures = []
        reponses = [
            (0, ""),  # le fichier d'etat existe
            (
                0,
                '[bascule] JSON: {"ok": true, "repaired": true, '
                '"message": "Une bascule interrompue a été annulée."}\n',
            ),
            (
                0,
                '[bascule] JSON: {"ok": true, "message": "La bêta est active."}\n',
            ),
        ]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: etat
        backend._simple_switch_worker("beta")
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertTrue(any("bascule-etat.json" in c for c in commandes))
        self.assertTrue(any(" reparer " in c for c in commandes), commandes)
        self.assertTrue(any(" basculer " in c for c in commandes), commandes)
        self.assertLess(
            next(i for i, c in enumerate(commandes) if " reparer " in c),
            next(i for i, c in enumerate(commandes) if " basculer " in c),
        )
        self.assertTrue(backend.fins[-1][0], backend.fins)

    def test_worker_repare_echec_n_efface_rien_et_le_dit(self):
        captures = []
        reponses = [
            (0, ""),
            (
                0,
                '[bascule] JSON: {"ok": false, '
                '"message": "La bascule interrompue n\'a pas pu être annulée."}\n',
            ),
        ]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self.fail("ne doit pas relire le canal")
        with self.assertRaises(RuntimeError):
            backend._simple_switch_worker("beta")
        self.assertFalse(backend.fins[-1][0])
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertFalse(any(" basculer " in c for c in commandes), commandes)

    def _apercu_bascule(self, ok=True, erreurs=None, donnees=None):
        charge = {
            "ok": ok,
            "errors": list(erreurs or []),
            "avertissements": [],
            "apps": {
                app: {
                    "version_source": f"1.{index}.0",
                    "version_cible": f"1.{index + 1}.0",
                    "schema_source": 5,
                    "schema_cible": 7,
                    "etat_bases": "compatible" if ok else "incompatible",
                    "structure_ok": ok,
                    "structure_raisons": [] if ok else ["table absente"],
                    "changements": [],
                    "ecriture": "hote",
                }
                for index, app in enumerate(fabsuite_ssh_gui.modes.APP_IDS)
            },
            "changements": {
                "compatible": ok,
                "bases": {},
                "versions": {},
                "donnees": donnees or {},
            },
            "sauvegarde": {
                "prevue": True,
                "faite": False,
                "message": "Les deux versions seront sauvegardées automatiquement avant tout changement.",
            },
        }
        return "[bascule] JSON: " + json.dumps(charge, ensure_ascii=False) + "\n"

    def test_apercu_bascule_montre_versions_bases_et_sauvegarde(self):
        captures = []
        reponses = [(0, self._apercu_bascule())]
        backend = self._backend_bascule(captures, reponses)
        etat = self._etat(active_channel="stable")
        backend.beta_status = lambda: etat
        resultat = backend.simple_switch_preview("beta")
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["source"], "stable")
        self.assertEqual(resultat["cible"], "beta")
        self.assertEqual(resultat["versions"][0]["app"], "FabHome")
        self.assertEqual(resultat["versions"][0]["source"], "1.0.0")
        self.assertEqual(resultat["versions"][0]["cible"], "1.1.0")
        self.assertEqual(resultat["bases"][0]["etat"], "compatible")
        self.assertTrue(resultat["bases"][0]["compatible"])
        self.assertIn("sauvegard", resultat["sauvegarde"].lower())
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertTrue(any(" preflight " in c for c in commandes), commandes)
        self.assertFalse(any(" basculer " in c for c in commandes), commandes)

    def test_apercu_bascule_refuse_si_structure_incompatible(self):
        captures = []
        erreurs = [
            "FabHome : la base source n'est pas compatible avec le code de la "
            "version cible (table « widgets_disponibles » absente). "
            "La bascule serait annulée ; rien n'a été copié."
        ]
        reponses = [(1, self._apercu_bascule(ok=False, erreurs=erreurs))]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self._etat(active_channel="stable")
        resultat = backend.simple_switch_preview("beta")
        self.assertFalse(resultat["ok"])
        self.assertIn("widgets_disponibles", resultat["message"])
        self.assertIn("Changement refusé", resultat["titre"])
        self.assertIn("Rien n'a été modifié", resultat["action"])
        self.assertEqual(resultat["preflight"]["bases"][0]["etat"], "incompatible")
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertFalse(any(" basculer " in c for c in commandes), commandes)

    def test_apercu_bascule_propose_fusion_sans_refus(self):
        captures = []
        phrases = [
            "1 humain de plus dans la bêta (annuaire, Annuaire).",
            "6 paramètres de plus dans la bêta (tableau de bord, FabBoard).",
        ]
        donnees = {
            "bascule_refusee": False,
            "fusion_proposee": True,
            "apps": {
                "fabhome": {
                    "etat": "fusion_proposee",
                    "ecarts": [
                        {
                            "base": "fabhome.db",
                            "table": "annuaire_humains",
                            "source": 3029,
                            "cible": 3030,
                            "source_seul": 0,
                            "cible_seul": 1,
                            "endroit": "annuaire",
                            "application": "Annuaire",
                        }
                    ],
                    "messages": [phrases[0]],
                },
                "fabboard": {
                    "etat": "fusion_proposee",
                    "ecarts": [
                        {
                            "base": "fabboard.db",
                            "table": "parametres",
                            "source": 24,
                            "cible": 30,
                            "source_seul": 0,
                            "cible_seul": 6,
                            "endroit": "tableau de bord",
                            "application": "FabBoard",
                        }
                    ],
                    "messages": [phrases[1]],
                },
            },
            "messages": phrases,
        }
        reponses = [(0, self._apercu_bascule(ok=True, donnees=donnees))]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self._etat(active_channel="stable")
        resultat = backend.simple_switch_preview("beta")
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(resultat["fusion_proposee"])
        self.assertFalse(resultat["donnees_bloquees"])
        self.assertEqual(resultat["donnees"], phrases)
        self.assertEqual(len(resultat["ecarts"]), 2)
        self.assertEqual(resultat["ecarts"][1]["application"], "FabBoard")
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertFalse(any(" basculer " in c for c in commandes), commandes)

    def test_worker_transmet_le_choix_fusion(self):
        captures = []
        reponses = [
            (0, '[bascule] JSON: {"ok": true, "message": "La bêta est active."}\n')
        ]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self._etat(active_channel="stable")
        backend._simple_switch_worker("beta", True)
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        basculer = [c for c in commandes if " basculer " in c]
        self.assertTrue(basculer, commandes)
        self.assertIn("--fusion-donnees", basculer[-1])

    def test_worker_sans_fusion_ne_transmet_pas_l_option(self):
        captures = []
        reponses = [
            (0, '[bascule] JSON: {"ok": true, "message": "La bêta est active."}\n')
        ]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self._etat(active_channel="stable")
        backend._simple_switch_worker("beta")
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        basculer = [c for c in commandes if " basculer " in c]
        self.assertTrue(basculer, commandes)
        self.assertNotIn("--fusion-donnees", basculer[-1])

    def test_apercu_bascule_expose_espace_disque_et_secrets(self):
        charge = {
            "ok": True,
            "errors": [],
            "avertissements": ["Secrets : FLASK_SECRET_KEY est vide dans stable.env."],
            "apps": {},
            "changements": {
                "compatible": True,
                "bases": {},
                "versions": {},
                "donnees": {},
                "espace_disque": {
                    "besoin_octets": 123456,
                    "message": "Espace disque : 120,6 ko à copier, 100,0 Mo de marge, 2,0 Go libres sur le serveur.",
                },
            },
        }
        apercu = fabsuite_ssh_gui.FabSuiteBackend._simple_switch_preview_data(
            charge, "stable", "beta"
        )
        self.assertIn("120,6 ko à copier", apercu["espace_disque"])
        self.assertTrue(
            any("FLASK_SECRET_KEY est vide" in m for m in apercu["messages"])
        )

    def test_worker_bascule_en_echec_montre_le_detail(self):
        captures = []
        charge = {
            "ok": False,
            "etape": "verification",
            "errors": ["Empreintes : FabHome/fabhome.db : contenu modifié pour fiches.nom après la bascule."],
            "message": "La bascule a été annulée : Empreintes.",
        }
        reponses = [(1, "[bascule] JSON: " + json.dumps(charge, ensure_ascii=False) + "\n")]
        backend = self._backend_bascule(captures, reponses)
        backend.beta_status = lambda: self._etat(active_channel="stable")
        backend._simple_switch_worker("beta")
        self.assertFalse(backend.fins[-1][0])
        self.assertIn("Détail :", backend.fins[-1][2])
        self.assertIn("contenu modifié pour fiches.nom", backend.fins[-1][2])

    def test_apercu_bascule_annonce_reparation_si_bascule_interrompue(self):
        captures = []
        backend = self._backend_bascule(captures, [(0, "")])
        backend.beta_status = lambda: self._etat(
            active_channel="stable", bascule_incomplete=True
        )
        resultat = backend.simple_switch_preview("beta")
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(resultat["reparation_requise"])
        self.assertIn("bascule interrompue", resultat["messages"][0])
        commandes = [c[1] for c in captures if c[0] == "cmd"]
        self.assertFalse(any(" basculer " in c for c in commandes), commandes)

    def test_fichier_local_manquant_dit_quoi_faire(self):
        classer = fabsuite_ssh_gui.FabSuiteBackend._simple_failure
        message, action = classer(
            RuntimeError(
                "Fichier local manquant: C:\\\\Users\\\\x\\\\suite_entretien.py. "
                "Le paquet du GUI est incomplet : relance run_fabsuite_ssh.ps1 -Update"
            )
        )
        self.assertIn("fichier", message.lower())
        self.assertIn("manque", message.lower())
        self.assertEqual(
            action,
            "Relance run_fabsuite_ssh.ps1 -Update sur le poste, puis réessaie.",
        )
        self.assertNotIn("Une étape", message)


GIT = shutil.which("git")


@unittest.skipUnless(GIT, "git introuvable : test de l'ecart ignore")
class EcartVersionDepotsReelsTest(unittest.TestCase):
    """Ecart avec `origin`, mesure par la vraie commande sur de vrais depots.

    Aucun faux git : un depot nu local sert d'`origin`, deux clones jouent le
    serveur et le dossier installe. Le temps des commits est fixe.
    """

    DATES = [
        "2026-12-08T10:00:00+0100",
        "2026-12-13T10:00:00+0100",
        "2026-12-13T11:00:00+0100",
        "2026-12-13T12:00:00+0100",
    ]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.racine = Path(self._tmp.name)
        self.origin = self.racine / "origin.git"
        self._git("init", "--bare", "-b", "main", str(self.origin))
        self.amont = self.racine / "amont"
        self._git("clone", str(self.origin), str(self.amont))
        self._commit(self.amont, 0)
        self._git("push", "-u", "origin", "main", cwd=self.amont)
        self.installe = self.racine / "installe"
        self._git("clone", str(self.origin), str(self.installe))

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, *arguments, cwd=None, date=None):
        environ = dict(os.environ)
        environ.update(
            {
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.invalid",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.invalid",
                "GIT_TERMINAL_PROMPT": "0",
            }
        )
        if date:
            # `%cs` lit la date de commit : sans cela, aujourd'hui.
            environ["GIT_COMMITTER_DATE"] = date
        return subprocess.run(
            [GIT, *arguments],
            cwd=str(cwd or self.racine),
            capture_output=True,
            text=True,
            env=environ,
            timeout=60,
        )

    def _commit(self, depot, index):
        date = self.DATES[index]
        (depot / "suivi.txt").write_text(f"etape {index}\n", encoding="utf-8")
        self._git("add", "suivi.txt", cwd=depot)
        resultat = self._git(
            "commit",
            "-m",
            f"etape {index}",
            f"--date={date}",
            cwd=depot,
            date=date,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def _publier(self, nombre):
        for index in range(1, nombre + 1):
            self._commit(self.amont, index)
        resultat = self._git("push", "origin", "main", cwd=self.amont)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def _ecart(self, dossier, branche="main"):
        commande = fabsuite_ssh_gui.commande_ecart_version(
            str(dossier), branche
        )
        resultat = subprocess.run(
            ["bash", "-c", commande],
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        return fabsuite_ssh_gui.parse_ecart_version(
            resultat.stdout, resultat.returncode
        )

    def _commit_local(self, depot):
        (depot / "local.txt").write_text("local\n", encoding="utf-8")
        self._git("add", "local.txt", cwd=depot)
        resultat = self._git(
            "commit",
            "-m",
            "travail local",
            "--date=2026-12-20T10:00:00+0100",
            cwd=depot,
            date="2026-12-20T10:00:00+0100",
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_dossier_en_retard_de_trois_commits(self):
        self._publier(3)
        verif = self._ecart(self.installe)
        self.assertEqual(verif["ecart"], 3, verif)
        self.assertEqual(verif["erreur"], "")
        self.assertEqual(verif["branche"], "main")
        self.assertEqual(verif["installe_date"], "2026-12-08")
        self.assertEqual(verif["disponible_date"], "2026-12-13")
        self.assertNotEqual(verif["installe_commit"], verif["disponible_commit"])
        court = self._git(
            "rev-parse", "--short", "origin/main", cwd=self.installe
        ).stdout.strip()
        self.assertEqual(verif["disponible_commit"], court)

    def test_dossier_a_jour_ecart_zero_avec_les_deux_dates(self):
        verif = self._ecart(self.installe)
        self.assertEqual(verif["ecart"], 0, verif)
        self.assertEqual(verif["erreur"], "")
        self.assertEqual(verif["installe_date"], "2026-12-08")
        self.assertEqual(verif["disponible_date"], "2026-12-08")
        self.assertEqual(verif["installe_commit"], verif["disponible_commit"])

    def test_commit_seulement_local_ne_compte_pas_comme_mise_a_jour(self):
        # Sens de comparaison : `HEAD..origin/main` ignore un commit present
        # seulement dans le dossier local.
        self._commit_local(self.installe)
        verif = self._ecart(self.installe)
        self.assertEqual(verif["ecart"], 0, verif)
        self.assertEqual(verif["disponible_date"], "2026-12-08")
        self.assertEqual(verif["installe_date"], "2026-12-20")

    def test_fetch_en_echec_nomme_la_cause_sans_ecart(self):
        self._git(
            "remote", "set-url", "origin", str(self.racine / "absent.git"),
            cwd=self.installe,
        )
        verif = self._ecart(self.installe)
        self.assertIsNone(verif["ecart"], verif)
        self.assertIn("interrogé", verif["erreur"])
        self.assertEqual(verif["installe_date"], "2026-12-08")
        self.assertEqual(verif["disponible_date"], "")

    def test_parse_ne_devine_pas_un_ecart_sans_fetch_reussi(self):
        verif = fabsuite_ssh_gui.parse_ecart_version(
            "fetch_code=128\ninstalle_commit=abc1234\ninstalle_date=2026-12-08\n",
            0,
        )
        self.assertIsNone(verif["ecart"])
        self.assertTrue(verif["erreur"])


class ModeSimpleParVersionTest(unittest.TestCase):
    """Chaque version a son environnement, ses réglages et sa bascule."""

    def _backend(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh", "host": "192.168.1.50"}
        backend._action_running = False
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend._resolve_remote_dir = lambda: "/home/fablab/fabsuite-installer"
        backend.lus = []
        backend.ecrits = {}

        def lire(chemin):
            backend.lus.append(chemin)
            return backend.ecrits.get(
                chemin,
                "FABSUITE_EXPOSITION='local'\nFABSUITE_DOMAIN=beta.mawheart.fr\nFABSUITE_OIDC_ENABLED='0'\n",
            )

        backend._read_remote_text = lire
        backend._write_remote_env = lambda chemin, contenu: backend.ecrits.__setitem__(
            chemin, contenu
        )
        backend.keycloak_state = lambda: {
            "ok": True,
            "etat": "arrete",
            "installe": False,
            "mode": "local",
            "message": "",
            "issuer": "",
            "issuer_local": "",
            "shared_username": "admin",
        }
        backend.beta_status = lambda: {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": True,
            "beta_containers": 0,
            "beta_dir": "/home/fablab/fablab-suite-beta",
            "stable_dir": "/home/fablab/fablab-suite",
            "beta_commit": "bbbbbbb",
            "stable_commit": "aaaaaaa",
            "beta_version": "1.55.1",
            "stable_version": "1.45.5",
            "beta_date": "2026-12-20",
            "stable_date": "2026-12-01",
            "beta_local_seulement": 0,
            "stable_local_seulement": 0,
            "error": "",
        }
        backend._exec_remote_capture = lambda commande, **kwargs: (0, "aaaaaaa")
        backend._simple_verifier_maj = lambda *args, **kwargs: {
            "ok": True,
            "titre": "Vérification réussie",
            "message": "",
            "details": [],
            "action": "",
        }
        return backend

    def test_plan_beta_lit_l_env_beta_et_les_deux_versions(self):
        backend = self._backend()
        plan = backend.simple_plan("beta")
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["canal"], "beta")
        self.assertEqual(plan["canal_label"], "la bêta")
        self.assertEqual(plan["env_path"], "/home/fablab/fablab-suite-beta/.env")
        self.assertIn("/home/fablab/fablab-suite-beta/.env", backend.lus)
        self.assertEqual(plan["channels"]["beta"]["version"], "1.55.1")
        self.assertEqual(plan["channels"]["stable"]["version"], "1.45.5")
        self.assertTrue(plan["channels"]["stable"]["active"])
        self.assertFalse(plan["channels"]["beta"]["active"])

    def test_plan_defaut_sur_la_version_active(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        plan = backend.simple_plan()
        self.assertEqual(plan["canal"], "beta")
        self.assertEqual(plan["active"], "beta")
        self.assertTrue(plan["channels"]["beta"]["active"])

    def test_domaine_beta_refuse_si_beta_inactive(self):
        backend = self._backend()
        backend._run_async = lambda label, cible: None
        resultat = backend.simple_install_update(
            "domaine", "local", "beta", "beta.mawheart.fr"
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("pas la version active", resultat["message"])
        self.assertIn("Basculer", resultat["action"])

    def test_domaine_beta_applique_au_bon_env(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        lance = []
        backend._run_async = lambda label, cible: lance.append((label, cible))
        resultat = backend.simple_install_update(
            "domaine", "local", "beta", "beta.mawheart.fr"
        )
        self.assertTrue(resultat["started"])
        self.assertEqual(len(lance), 1)
        self.assertIn("beta.mawheart.fr", backend.simple_addresses(
            {"FABSUITE_DOMAINE": "beta.mawheart.fr"}, "domaine"
        )[0]["url"])

    def test_domaine_invalide_refuse(self):
        backend = self._backend()
        backend._run_async = lambda label, cible: None
        resultat = backend.simple_install_update(
            "domaine", "local", "beta", "http://pas un domaine"
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("domaine", resultat["titre"].lower())

    def test_https_local_refuse_pour_la_beta(self):
        backend = self._backend()
        resultat = backend.simple_install_update("https-local", "local", "beta")
        self.assertFalse(resultat["ok"])
        self.assertIn("stable", resultat["message"].lower())

    def test_health_save_env_beta_ecrit_dans_l_env_beta(self):
        backend = self._backend()
        resultat = backend.health_save_env(
            {"FABSUITE_EXPOSITION": "domaine", "FABSUITE_DOMAINE": "beta.mawheart.fr"},
            "beta",
        )
        self.assertNotIn("error", resultat)
        chemin_beta = "/home/fablab/fablab-suite-beta/.env"
        self.assertIn(chemin_beta, backend.ecrits)
        self.assertIn("FABSUITE_DOMAINE='beta.mawheart.fr'", backend.ecrits[chemin_beta])
        stable_path = "/home/fablab/fabsuite-installer/fabsuite-ubuntu.env"
        self.assertNotIn(stable_path, backend.ecrits)

    def _worker_beta(self):
        backend = self._backend()
        ordre = []
        fins = []
        enregistre = []
        backend._simple_progress = lambda pct, texte, etape="": None
        backend._simple_done = lambda ok, titre, message, action="", compte=None: fins.append(
            (ok, message)
        )
        backend.health_save_env = lambda valeurs, canal="stable": (
            enregistre.append((valeurs, canal)) or {}
        )
        backend._action_upload_files_worker = lambda: ordre.append("fichiers")
        backend._audit_worker = lambda: ordre.append("audit")
        backend._update_worker = lambda: ordre.append("update-stable")
        backend._install_worker = lambda: ordre.append("install-stable")
        backend._install_beta_worker = lambda *a, **k: ordre.append("beta-install")
        backend._run_operation_via_core = lambda op: ordre.append("restart-stable")
        backend._simple_beta_action = lambda action, timeout_sec=300: ordre.append(
            "beta-" + action
        )
        backend._ecart_avec_origine = lambda dossier, branche: {
            "branche": branche,
            "ecart": 0,
            "installe_commit": "bbbbbbb",
            "installe_date": "2026-12-20",
            "disponible_commit": "bbbbbbb",
            "disponible_date": "2026-12-20",
            "erreur": "",
        }
        backend._log = lambda texte: None
        return backend, ordre, fins, enregistre

    def test_worker_beta_enregistre_domaine_sur_beta_et_redemarre_beta(self):
        backend, ordre, fins, enregistre = self._worker_beta()
        backend._simple_install_update_worker(
            "domaine", "local", "beta", "beta.mawheart.fr"
        )
        self.assertIn(
            (
                {
                    "FABSUITE_EXPOSITION": "domaine",
                    "FABSUITE_OIDC_ENABLED": "0",
                    "FABSUITE_DOMAINE": "beta.mawheart.fr",
                    "FABSUITE_LOCAL_IP": "",
                },
                "beta",
            ),
            enregistre,
        )
        self.assertIn("beta-start", ordre)
        self.assertNotIn("restart-stable", ordre)
        self.assertNotIn("update-stable", ordre)
        self.assertTrue(fins[-1][0])
        self.assertIn("bêta", fins[-1][1])

    def test_worker_stable_ne_touche_pas_la_beta(self):
        backend, ordre, fins, enregistre = self._worker_beta()
        backend._simple_install_update_worker("local", "local", "stable", "")
        self.assertEqual(enregistre[0][1], "stable")
        self.assertNotIn("beta-start", ordre)
        self.assertNotIn("beta-install", ordre)

    def test_bascule_refusee_si_cible_non_installee(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["beta_installed"] = False
        backend.beta_status = lambda: etat
        resultat = backend.simple_switch("beta")
        self.assertFalse(resultat["ok"])
        self.assertIn("pas installée", resultat["message"])

    def test_bascule_refusee_si_deja_active(self):
        backend = self._backend()
        resultat = backend.simple_switch("stable")
        self.assertFalse(resultat["ok"])
        self.assertIn("déjà", resultat["message"])

    def test_bascule_lance_le_worker(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        lance = []
        backend._run_async = lambda label, cible: lance.append(cible)
        resultat = backend.simple_switch("stable")
        self.assertTrue(resultat["started"])
        self.assertEqual(lance[0].__name__, "<lambda>")

    def test_bascule_ne_deduit_pas_le_canal_des_conteneurs(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "stable"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        lance = []
        backend._run_async = lambda label, cible: lance.append(cible)
        resultat = backend.simple_switch("beta")
        self.assertTrue(resultat["started"], resultat)
        self.assertEqual(len(lance), 1)

    def test_bascule_refusee_si_canal_actif_inconnu(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = ""
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        resultat = backend.simple_switch("beta")
        self.assertFalse(resultat["ok"])
        self.assertIn("inconnue", resultat["titre"].lower())

    def test_mise_en_route_beta_refusee_si_seulement_des_conteneurs(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "stable"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        backend._run_async = lambda label, cible: None
        resultat = backend.simple_install_update("local", "local", "beta", "")
        self.assertFalse(resultat["ok"])
        self.assertIn("pas la version active", resultat["message"])

    def test_mise_en_route_refusee_si_canal_actif_inconnu(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = ""
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        backend._run_async = lambda label, cible: None
        resultat = backend.simple_install_update("local", "local", "beta", "")
        self.assertFalse(resultat["ok"])
        self.assertIn("inconnue", resultat["titre"].lower())

    def test_parcours_local_beta_sans_domaine_ni_dns(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        backend.ecrits["/home/fablab/fablab-suite-beta/.env"] = (
            "FABSUITE_EXPOSITION='local'\n"
            "FABSUITE_DOMAINE=''\n"
            "FABSUITE_OIDC_ENABLED='0'\n"
        )
        plan = backend.simple_plan("beta")
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["canal"], "beta")
        self.assertEqual(plan["exposition"], "local")
        self.assertEqual(plan["domaine"], "")
        self.assertEqual(plan["connexion"], "local")
        urls = [ligne["url"] for ligne in plan["addresses"]]
        self.assertEqual(len(urls), 5)
        for url in urls:
            self.assertTrue(url.startswith("http://192.168.1.50:"), urls)
            self.assertNotIn("mawheart", url)

    def test_parcours_local_beta_compte_local_efface_le_domaine(self):
        backend, ordre, fins, enregistre = self._worker_beta()
        backend.ecrits["/home/fablab/fablab-suite-beta/.env"] = (
            "FABSUITE_EXPOSITION='domaine'\n"
            "FABSUITE_DOMAINE='beta.mawheart.fr'\n"
            "FABSUITE_OIDC_ENABLED='0'\n"
        )
        backend._simple_install_update_worker("local", "local", "beta", "")
        valeurs, canal = enregistre[0]
        self.assertEqual(canal, "beta")
        self.assertEqual(valeurs["FABSUITE_EXPOSITION"], "local")
        self.assertEqual(valeurs["FABSUITE_DOMAINE"], "")
        self.assertIn("beta-start", ordre)
        self.assertNotIn("restart-stable", ordre)
        self.assertTrue(fins[-1][0])
        self.assertIn("bêta", fins[-1][1])

    def test_plan_local_beta_sso_sans_domaine(self):
        backend = self._backend()
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        lignes = [
            "FABSUITE_EXPOSITION='local'",
            "FABSUITE_DOMAINE=''",
            "FABSUITE_OIDC_ENABLED='1'",
        ]
        lignes += [f"{cle}='valeur'" for cle in fabsuite_ssh_gui.OIDC_REQUIRED]
        backend.ecrits["/home/fablab/fablab-suite-beta/.env"] = "\n".join(lignes) + "\n"
        plan = backend.simple_plan("beta")
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["exposition"], "local")
        self.assertEqual(plan["connexion"], "sso")
        self.assertTrue(plan["sso_available"])
        self.assertEqual(plan["domaine"], "")
        for ligne in plan["addresses"]:
            self.assertTrue(ligne["url"].startswith("http://192.168.1.50:"))
            self.assertNotIn("mawheart", ligne["url"])

    def test_parcours_local_beta_sso_sans_domaine(self):
        backend = self._backend()
        backend.state["host"] = "192.168.1.50"
        etat = backend.beta_status()
        etat["active_channel"] = "beta"
        etat["beta_containers"] = 5
        backend.beta_status = lambda: etat
        backend._run_async = lambda label, cible: None
        resultat = backend.simple_install_update("local", "sso", "beta", "")
        self.assertTrue(resultat["started"], resultat)

        backend, _ordre, fins, enregistre = self._worker_beta()
        appels = []
        backend._simple_preparer_connexion = lambda canal="stable": (
            appels.append(canal)
            or {"resume": "La connexion est prête.", "compte": {"utilisateur": "admin", "nouveau": False}}
        )
        backend._simple_install_update_worker("local", "sso", "beta", "")
        self.assertEqual(appels, ["beta"])
        valeurs, canal = enregistre[0]
        self.assertEqual(canal, "beta")
        self.assertEqual(valeurs["FABSUITE_EXPOSITION"], "local")
        self.assertEqual(valeurs["FABSUITE_OIDC_ENABLED"], "1")
        self.assertEqual(valeurs["FABSUITE_DOMAINE"], "")
        self.assertTrue(fins[-1][0])

    def test_keycloak_beta_ecrit_dans_env_beta_sans_url_stable(self):
        backend = self._backend()
        backend._ensure_remote_helper_ready = lambda: "/home/fablab/fabsuite-installer"
        backend._resolve_local_installer_file = lambda nom: Path("/absent", nom)
        commandes = []
        backend._exec_remote_capture = lambda commande, **kwargs: (
            commandes.append(commande) or (0, '[keycloak] JSON: {"ok": true}')
        )
        reponse = backend._simple_keycloak_app_env(
            "beta", "https://keycloak.mawheart.fr/realms/fabsuite",
            ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
        )
        self.assertTrue(reponse["ok"])
        commande = commandes[-1]
        self.assertIn("--base /home/fablab/fablab-suite/keycloak", commande)
        self.assertIn("--env-file /home/fablab/fablab-suite-beta/.env", commande)
        self.assertIn("app-env", commande)


class VerificationApresMajTest(unittest.TestCase):
    """Contrôle automatique après mise à jour : apps, versions, bases."""

    def _backend(self, sorties):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend._ensure_remote_helper_ready = lambda: "/home/fablab/fabsuite-installer"
        backend._simple_env_path = lambda canal, etat: "/home/fablab/fablab-suite/fabsuite-ubuntu.env"
        backend._ensure_remote_demarrage_module = lambda remote_dir: remote_dir + "/fabsuite_demarrage.py"
        backend._ensure_remote_empreintes_module = lambda remote_dir, dossier: dossier + "/scripts/empreintes_bases.py"
        backend._log = lambda texte: None
        appels = []

        def executer(commande, timeout_sec=20, log_output=False):
            appels.append(commande)
            return sorties.pop(0)

        backend._exec_remote_capture = executer
        backend.appels = appels
        return backend

    @staticmethod
    def _rapport(app_state="ok", cause=""):
        apps = []
        for index, app in enumerate(fabsuite_ssh_gui.modes.APP_IDS):
            apps.append(
                {
                    "id": app,
                    "label": fabsuite_ssh_gui.modes.APP_LABELS.get(app, app),
                    "state": app_state if index == 0 else "ok",
                    "cause": cause,
                    "detail": "",
                }
            )
        return json.dumps(
            {"state": app_state, "summary": cause, "channels": [{"name": "stable", "apps": apps}]}
        )

    @staticmethod
    def _bases(lignes=3, integrite="ok"):
        return json.dumps(
            {
                "bases": {
                    "FabHome/fabhome.db": {
                        "integrite": integrite,
                        "tables": {"fiches": {"lignes": lignes}},
                    }
                }
            }
        )

    def test_verification_reussie_cinq_apps_et_bases_pleines(self):
        backend = self._backend([(0, self._rapport()), (0, self._bases())])
        resultat = backend._simple_verifier_maj(
            "stable", "/home/fablab/fablab-suite", {}
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(any("fabsuite_demarrage.py" in c for c in backend.appels))
        self.assertTrue(any("empreintes_bases.py relever" in c for c in backend.appels))
        self.assertTrue(any("--sortie -" in c for c in backend.appels))

    def test_echec_app_ou_version_donne_le_detail(self):
        backend = self._backend(
            [
                (1, self._rapport("blocked", "version servie 1.0.0 au lieu de 2.0.0")),
                (0, self._bases()),
            ]
        )
        resultat = backend._simple_verifier_maj(
            "stable", "/home/fablab/fablab-suite", {}
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("Vérification après mise à jour en échec", resultat["titre"])
        self.assertTrue(
            any("FabHome" in d and "2.0.0" in d for d in resultat["details"]),
            resultat["details"],
        )
        self.assertIn("FabHome", resultat["message"])

    def test_echec_base_vide_ou_abimee_donne_le_detail(self):
        backend = self._backend(
            [
                (0, self._rapport()),
                (0, self._bases(lignes=0, integrite="malformed")),
            ]
        )
        resultat = backend._simple_verifier_maj(
            "stable", "/home/fablab/fablab-suite", {}
        )
        self.assertFalse(resultat["ok"])
        details = " ".join(resultat["details"])
        self.assertIn("intégrité SQLite en échec", details)
        self.assertIn("base vide (0 ligne", details)

    def test_installation_neuve_accepte_une_base_encore_vide(self):
        backend = self._backend(
            [
                (0, self._rapport()),
                (0, self._bases(lignes=0)),
            ]
        )
        resultat = backend._simple_verifier_maj(
            "stable", "/home/fablab/fablab-suite", {}, exiger_donnees=False
        )
        self.assertTrue(resultat["ok"], resultat)


if __name__ == "__main__":
    unittest.main()
