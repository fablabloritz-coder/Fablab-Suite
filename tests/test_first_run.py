"""Premier ecran du centre de controle : serveur existant ou guide.

Trois familles de controles :

- le balisage : deux choix seuls, le formulaire de connexion et le guide en
  quatre etapes, sans toucher au mode simple ni a l'interface avancee ;
- le pilote `tests/js/first_run_check.js` : affichage conditionnel, prerempli,
  quatre echecs distincts, succes et appel Eel reellement fait ;
- le backend : classement des echecs (injoignable, SSH ferme, identifiants,
  droits), et enregistrement de l'adresse sans mot de passe sur le disque.

Le mot de passe ne doit jamais apparaitre dans `~/.fabsuite_ssh_gui.json`.
"""

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Stubs minimalistes : le GUI importe Eel/paramiko au chargement.
if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui  # noqa: E402

HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
CSS = ROOT / "web" / "css" / "app.css"
DRIVER = ROOT / "tests" / "js" / "first_run_check.js"
NODE = shutil.which("node")


class PremierEcranMarkupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")

    def _bloc(self):
        debut = self.html.index('id="firstRun"')
        fin = self.html.index('id="simpleShell"', debut)
        return self.html[debut:fin]

    def test_le_premier_ecran_precede_le_mode_simple(self):
        self.assertLess(
            self.html.index('id="firstRun"'), self.html.index('id="simpleShell"')
        )
        self.assertIn('class="first-run d-none"', self.html)
        # Il disparait pour qui a deja un serveur, sans toucher aux coquilles.
        self.assertIn('id="appShell"', self.html)
        self.assertIn('<body class="mode-simple">', self.html)

    def test_deux_choix_et_rien_d_autre(self):
        bloc = self._bloc()
        choix = re.findall(r'class="first-run-choice"[^>]*id="([^"]+)"', bloc)
        self.assertEqual(choix, ["firstRunHasServer", "firstRunNoServer"])
        self.assertIn("J'ai déjà un serveur", bloc)
        self.assertIn("Je n'en ai pas encore", bloc)
        self.assertNotIn("Exposition", bloc)

    def test_connexion_et_mot_de_passe_jamais_enregistre(self):
        bloc = self._bloc()
        for identifiant in ("firstRunHost", "firstRunUser", "firstRunTest"):
            self.assertIn(f'id="{identifiant}"', bloc)
        texte = " ".join(bloc.split())
        self.assertIn("Le mot de passe n'est jamais enregistré sur ce poste", texte)
        self.assertIn("Clé SSH", texte)
        self.assertIn('id="firstRunKeyPath"', bloc)
        self.assertIn('id="firstRunAuthKey"', bloc)

    def test_le_mot_de_passe_est_le_choix_normal(self):
        """La phrase sous les deux options dit que le mot de passe sert une fois."""
        bloc = self._bloc()
        texte = " ".join(bloc.split())
        self.assertIn(
            "Le mot de passe sert une seule fois. Ensuite, la fenêtre crée sa "
            "propre clé pour ce poste : tu n'as plus rien à taper.",
            texte,
        )
        self.assertIn("first-run-auth-note", bloc)
        # Le choix normal reste en clair : plus de badge « recommandé » sur
        # la clé SSH, qui laissait croire qu'un fichier de clé était requis.
        self.assertIn(
            "Seulement si tu as déjà une clé sur ce poste. Sinon, laisse "
            "« Mot de passe » : la clé sera créée toute seule.",
            texte,
        )
        self.assertIn("la clé sera posée automatiquement", texte)
        self.assertIn("C:\\Users\\toi\\.ssh\\id_ed25519", texte)

    def test_guide_quatre_etapes_avec_verification(self):
        bloc = self._bloc()
        self.assertEqual(bloc.count('class="first-run-step"'), 4)
        self.assertEqual(bloc.count("Ce que tu dois voir"), 4)
        self.assertEqual(bloc.count("Où vérifier"), 4)
        texte = " ".join(bloc.split())
        self.assertIn("Installer Ubuntu sur la machine", texte)
        self.assertIn("Fixer son adresse IP", texte)
        self.assertIn("Activer SSH", texte)
        self.assertIn("Noter l'adresse IP", texte)
        self.assertIn("systemctl status ssh", texte)
        self.assertIn("hostname -I", texte)
        self.assertIn("C'est fait, je continue", texte)
        self.assertIn('id="tutorialHost"', bloc)

    def test_succes_et_rendu_des_quatre_cas(self):
        bloc = self._bloc()
        self.assertIn('id="firstRunSuccess"', bloc)
        self.assertIn('id="firstRunContinue"', bloc)
        # Le script affiche titre, phrase et action venus du backend, sans
        # inventer un message technique.
        self.assertTrue("first-run-error-title" in self.js)
        self.assertTrue("first-run-error-action" in self.js)
        self.assertTrue("À faire : " in self.js)
        self.assertTrue("premierEcranNecessaire" in self.js)
        self.assertTrue("eel.test_ssh_connection(" in self.js)

    def test_retour_depuis_l_interface_avancee(self):
        bloc = self._bloc()
        # L'entree est dans le menu de gauche de l'interface avancee.
        self.assertIn('id="sidebarPremierEcran"', self.html)
        self.assertIn("Premier écran</button>", self.html)
        self.assertIn('id="firstRunServer"', bloc)
        self.assertIn('id="firstRunGuide"', bloc)
        self.assertIn("Revoir le guide « Je n'en ai pas encore »", bloc)
        self.assertIn('id="firstRunForget"', bloc)
        self.assertIn('id="firstRunForgetConfirm"', bloc)
        self.assertIn('id="firstRunForgetConfirmOk"', bloc)
        self.assertIn('id="firstRunForgetCancel"', bloc)
        self.assertIn('id="firstRunTutorialClose"', bloc)
        texte = " ".join(bloc.split())
        # La promesse dit l'endroit exact du retour.
        self.assertIn("dans le menu de gauche, en bas, « Premier écran »", texte)
        # La confirmation dit ce qui est perdu et ce qui reste.
        self.assertIn("Oublier ce serveur ?", texte)
        self.assertIn("l'hôte, l'identifiant, le port et le chemin de la clé SSH", texte)
        self.assertIn("Un mot de passe n'est jamais enregistré ici", texte)
        self.assertIn("Les données du serveur ne sont pas touchées", texte)
        self.assertIn("Les journaux locaux sont gardés", texte)
        self.assertIn("function revoirGuidePremierEcran()", self.js)
        self.assertIn("eel.oublier_serveur(", self.js)

    def test_case_de_retrait_decochée_par_defaut(self):
        bloc = self._bloc()
        self.assertIn("Retirer aussi ma clé de ce serveur", bloc)
        balise = re.search(r'<input[^>]*id="firstRunForgetKey"[^>]*>', bloc)
        self.assertIsNotNone(balise)
        self.assertNotIn("checked", balise.group(0))
        texte = " ".join(bloc.split())
        self.assertIn("Sans cette case : le serveur garde l'accès par clé", texte)
        self.assertIn("Avec cette case : le serveur ne garde plus cet accès", texte)
        self.assertIn('id="firstRunKeyNote"', bloc)
        self.assertIn('id="firstRunForgetNote"', bloc)

    def test_css_et_charte(self):
        self.assertIn(".first-run {", self.css)
        self.assertIn("animation: first-run-in 140ms", self.css)
        self.assertIn("@media (max-width: 700px)", self.css)
        self.assertIn("#75c4ed", self.css)


@unittest.skipUnless(NODE, "node introuvable : test du premier ecran ignore")
class PremierEcranJsTest(unittest.TestCase):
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
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_entree_premier_ecran_dans_l_interface_avancee(self):
        gestion = self.mesures["gestion"]
        self.assertTrue(gestion["visible"])
        self.assertTrue(gestion["gestion"])
        self.assertFalse(gestion["choix"])

    def test_guide_ouvert_depuis_l_interface_avancee_sans_effacer(self):
        guide = self.mesures["guideDepuisAvance"]
        self.assertTrue(guide["tutoriel"])
        self.assertFalse(guide["gestion"])
        # Aucun appel Eel : rien n'est efface.
        self.assertEqual(guide["appels"], [])
        self.assertEqual(guide["hote"], "192.168.1.50")

    def test_oubli_ramene_le_premier_ecran(self):
        oubli = self.mesures["oubli"]
        self.assertTrue(oubli["resultat"])
        # Case decochee : le serveur garde l'acces par cle.
        self.assertEqual(oubli["appels"], [["oublier_serveur", [False]]])
        self.assertTrue(oubli["visible"])
        self.assertTrue(oubli["choix"])
        self.assertFalse(oubli["gestion"])
        self.assertEqual(oubli["hote"], "")

    def test_cle_du_poste_reprise_apres_oubli(self):
        cle = self.mesures["cleReutilisee"]
        self.assertEqual(cle["appels"], [["oublier_serveur", [False]]])
        self.assertEqual(cle["cle"], "/home/fablab/.ssh/fabsuite_ed25519")
        self.assertTrue(cle["radioCle"])
        self.assertFalse(cle["radioMotDePasse"])
        self.assertIn("encore là", cle["noteCle"])
        self.assertIn("first-run-key--ok", cle["noteCleClasse"])
        # Le retrait a echoue : l'ecran le dit clairement.
        self.assertIn("reste sur le serveur", cle["noteOubli"])
        self.assertIn("first-run-key--note", cle["noteOubliClasse"])

    def test_sans_cle_du_poste_le_champ_reste_vide(self):
        sans = self.mesures["sansCle"]
        self.assertEqual(sans["cle"], "")
        self.assertFalse(sans["radioCle"])
        self.assertEqual(sans["noteCle"], "")
        self.assertIn("d-none", sans["noteCleClasse"])

    def test_retrait_de_la_cle_coche_est_transmis(self):
        self.assertEqual(
            self.mesures["retraitCleCoche"]["appels"],
            [["oublier_serveur", [True]]],
        )

    def test_affiche_seulement_sans_serveur(self):
        sans = self.mesures["premierEcran"]
        self.assertTrue(sans["visible"])
        self.assertEqual(sans["corps"], "premier-ecran")
        self.assertTrue(sans["choix"])
        self.assertFalse(sans["connexion"])
        self.assertFalse(sans["tutoriel"])
        self.assertFalse(sans["succes"])
        avec = self.mesures["avecServeur"]
        self.assertFalse(avec["visible"])
        self.assertFalse(avec["necessaire"])

    def test_prerempli_et_choix_de_la_cle(self):
        prerempli = self.mesures["prerempli"]
        self.assertEqual(prerempli["hote"], "192.168.1.50")
        self.assertEqual(prerempli["utilisateur"], "fablab")
        self.assertEqual(prerempli["port"], "2222")
        self.assertEqual(prerempli["cle"], "~/.ssh/id_ed25519")
        self.assertTrue(prerempli["radioCle"])
        self.assertTrue(prerempli["blocCle"])
        self.assertFalse(prerempli["blocMotDePasse"])
        mot_de_passe = self.mesures["methodeMotDePasse"]
        self.assertFalse(mot_de_passe["radioCle"])
        self.assertTrue(mot_de_passe["radioMotDePasse"])
        self.assertFalse(mot_de_passe["blocCle"])
        self.assertTrue(mot_de_passe["blocMotDePasse"])

    def test_quatre_echecs_distincts_avec_action(self):
        echecs = self.mesures["echecs"]
        self.assertEqual(
            sorted(echecs), ["droits", "identifiants", "injoignable", "sshFerme"]
        )
        titres = set()
        messages = set()
        for nom, mesure in echecs.items():
            self.assertTrue(mesure["visible"], nom)
            titres.add(mesure["titre"])
            messages.add(mesure["texte"])
            self.assertIn("À faire :", mesure["action"], nom)
        self.assertEqual(len(titres), 4, "un titre different par cas")
        self.assertEqual(len(messages), 4, "une phrase differente par cas")

    def test_cle_installee_affiche_la_phrase_de_confort(self):
        etat = self.mesures["cleInstallee"]
        self.assertIn("prochaine fois", etat["texte"])
        self.assertIn("first-run-key--ok", etat["className"])

    def test_cle_impossible_reste_non_bloquant(self):
        etat = self.mesures["cleEchec"]
        self.assertIn("mot de passe reste disponible", etat["texte"])
        self.assertIn("first-run-key--note", etat["className"])

    def test_succes_et_appel_eel(self):
        succes = self.mesures["succes"]
        self.assertTrue(succes["vue"])
        self.assertFalse(succes["choix"])
        self.assertIn("enregistre", succes["texte"])

        appel = self.mesures["appelReussi"]
        self.assertTrue(appel["resultat"])
        self.assertEqual(len(appel["appels"]), 1)
        nom, arguments = appel["appels"][0]
        self.assertEqual(nom, "test_ssh_connection")
        self.assertEqual(
            arguments,
            ["192.168.1.50", "fablab", "22", "password", "secret-de-test", ""],
        )
        self.assertTrue(appel["vue"])

        echoue = self.mesures["appelEchoue"]
        self.assertFalse(echoue["resultat"])
        self.assertEqual(echoue["appelle"], "test_ssh_connection")
        self.assertIn("Serveur injoignable", echoue["erreur"])
        self.assertFalse(echoue["vueSucces"])


class _ErreurAuthEnvironnement(Exception):
    pass


class _ErreurSSHEnvironnement(Exception):
    pass


class _ConnexionFictive:
    """Socket TCP deja ouverte : `create_connection` est utilise en `with`."""

    def __enter__(self):
        return self

    def __exit__(self, *arguments):
        return False


class _FauxClientPremierEcran:
    """Client paramiko minimal : connexion, sortie de commande, fermeture."""

    def __init__(self, sortie=b"OK\n", erreur=None, sortie_cle=b"AJOUTEE\n"):
        self.sortie = sortie
        self.sortie_cle = sortie_cle
        self.erreur = erreur
        self.kwargs = None
        self.ferme = False
        self.commandes = []

    def set_missing_host_key_policy(self, politique):
        self.politique = politique

    def connect(self, **kwargs):
        self.kwargs = kwargs
        if self.erreur is not None:
            raise self.erreur

    def get_transport(self):
        return None

    def exec_command(self, commande, timeout=None):
        def flux(donnees):
            return types.SimpleNamespace(read=lambda: donnees)

        self.commandes.append(commande)
        donnees = self.sortie_cle if "authorized_keys" in commande else self.sortie
        return flux(b""), flux(donnees), flux(b"")

    def close(self):
        self.ferme = True


class PremierEcranCleTest(unittest.TestCase):
    """Cle du poste : reprise au retour, et retrait cible sur le serveur."""

    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._log = lambda message: None
        self.backend.disconnect_ssh = lambda silent=False: None
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.racine = Path(self.dossier.name)
        self.ssh = self.racine / ".ssh"
        self.ssh.mkdir()
        self.backend._dossier_cle_locale = lambda: self.ssh
        self.config = self.racine / "config.json"
        ancien_chemin = fabsuite_ssh_gui.CONFIG_PATH
        fabsuite_ssh_gui.CONFIG_PATH = self.config
        self.addCleanup(
            lambda: setattr(fabsuite_ssh_gui, "CONFIG_PATH", ancien_chemin)
        )
        self.notre = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINOTRE fabsuite"
        self.autre = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAUTRE autre"

    def _ecrire_cle(self, avec_privee=True):
        (self.ssh / "fabsuite_ed25519.pub").write_text(
            self.notre + "\n", encoding="utf-8"
        )
        if avec_privee:
            (self.ssh / "fabsuite_ed25519").write_text(
                "privee", encoding="utf-8"
            )

    def test_la_cle_du_poste_est_vue_quand_elle_existe(self):
        self._ecrire_cle()
        self.assertEqual(
            self.backend._cle_locale_existante(),
            str(self.ssh / "fabsuite_ed25519"),
        )

    def test_sans_cle_aucun_chemin_n_est_rendu(self):
        self.assertEqual(self.backend._cle_locale_existante(), "")

    @unittest.skipUnless(shutil.which("bash"), "bash introuvable")
    def test_retrait_ne_touche_que_la_ligne_de_notre_cle(self):
        fichier = self.ssh / "authorized_keys"
        fichier.write_text(self.autre + "\n" + self.notre + "\n", encoding="utf-8")
        os.chmod(fichier, 0o600)

        script = self.backend._script_retrait_cle(self.notre)
        proc = subprocess.run(
            ["bash", "-c", script],
            env=dict(os.environ, HOME=str(self.racine)),
            capture_output=True,
            text=True,
            timeout=30,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("RETIREE", proc.stdout)
        self.assertEqual(
            fichier.read_text(encoding="utf-8").splitlines(), [self.autre]
        )
        self.assertEqual(stat.S_IMODE(fichier.stat().st_mode), 0o600)
        sauvegardes = list(self.ssh.glob("authorized_keys.fabsuite-*.bak"))
        self.assertEqual(len(sauvegardes), 1)
        self.assertIn(self.notre, sauvegardes[0].read_text(encoding="utf-8"))

    def test_retrait_absent_dit_que_rien_n_est_parti(self):
        self._ecrire_cle()
        self.backend.client = object()
        with mock.patch.object(
            self.backend, "_exec_remote_simple", lambda commande: "ABSENTE\n"
        ):
            fait, message = self.backend._retirer_cle_serveur()
        self.assertFalse(fait)
        self.assertIn("pas dans authorized_keys", message)

    def test_echec_du_retrait_dit_que_la_cle_reste(self):
        self._ecrire_cle()
        self.backend.client = object()
        with mock.patch.object(
            self.backend, "_exec_remote_simple", side_effect=RuntimeError("boom")
        ):
            fait, message = self.backend._retirer_cle_serveur()
        self.assertFalse(fait)
        self.assertIn("reste sur le serveur", message)

    def test_oubli_avec_retrait_rend_le_message_et_la_cle_locale(self):
        self._ecrire_cle()
        self.backend.client = object()
        message = "Le retrait a échoué : la clé reste sur le serveur."
        with mock.patch.object(
            self.backend, "_retirer_cle_serveur", return_value=(False, message)
        ):
            resultat = self.backend.oublier_serveur(True)
        self.assertTrue(resultat["ok"])
        self.assertFalse(resultat["cle_retiree"])
        self.assertEqual(resultat["cle_message"], message)
        self.assertEqual(
            Path(resultat["cle_locale"]).name, "fabsuite_ed25519"
        )
        self.assertEqual(resultat["state"]["host"], "")


class PremierEcranBackendTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend._log = lambda message: None
        self.backend._set_connection_status = lambda texte: None
        self.backend._refresh_actions_state = lambda: None
        self.backend._exec_remote_simple = lambda commande: "/home/fablab\n"
        self.dossier_cle = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier_cle.cleanup)
        self.cle_privee = Path(self.dossier_cle.name) / "fabsuite_ed25519"
        self.backend._cle_locale = lambda: (
            self.cle_privee,
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITEST fabsuite",
        )
        self.enregistre = []
        self.backend._save_config = lambda: self.enregistre.append(
            dict(self.backend.state)
        )
        self.backend.disconnect_ssh = lambda silent=False: None

        self.patch_reseau = mock.patch.object(
            fabsuite_ssh_gui.socket, "getaddrinfo", lambda *a, **k: []
        )
        self.patch_reseau.start()
        self.addCleanup(self.patch_reseau.stop)
        self.patch_connexion = mock.patch.object(
            fabsuite_ssh_gui.socket,
            "create_connection",
            lambda *a, **k: _ConnexionFictive(),
        )
        self.patch_connexion.start()
        self.addCleanup(self.patch_connexion.stop)
        self.ancien_paramiko = fabsuite_ssh_gui.paramiko
        self.addCleanup(
            lambda: setattr(fabsuite_ssh_gui, "paramiko", self.ancien_paramiko)
        )

    def _brancher(self, client):
        fabsuite_ssh_gui.paramiko = types.SimpleNamespace(
            SSHClient=lambda: client,
            AutoAddPolicy=lambda: "policy",
            AuthenticationException=_ErreurAuthEnvironnement,
            SSHException=_ErreurSSHEnvironnement,
        )

    def _tester(self, **remplacements):
        parametres = dict(
            host="192.168.1.50",
            user="fablab",
            port="22",
            auth="password",
            password="secret",
            key_path="",
        )
        parametres.update(remplacements)
        return self.backend.test_ssh_connection(**parametres)

    def test_sans_adresse_refuse_avant_le_reseau(self):
        resultat = self._tester(host="", user="")
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["code"], "saisie")
        self.assertEqual(self.enregistre, [])

    def test_action_en_cours_refuse_le_test(self):
        self.backend._action_running = True
        resultat = self._tester()
        self.assertEqual(resultat["code"], "action")
        self.assertEqual(self.enregistre, [])

    def test_serveur_qui_refuse_le_port_dit_ssh_ferme(self):
        with mock.patch.object(
            fabsuite_ssh_gui.socket,
            "create_connection",
            side_effect=ConnectionRefusedError("refused"),
        ):
            resultat = self._tester()
        self.assertEqual(resultat["code"], "ssh_ferme")
        self.assertIn("SSH", resultat["titre"])
        self.assertEqual(self.enregistre, [])

    def test_delai_depasse_dit_injoignable(self):
        with mock.patch.object(
            fabsuite_ssh_gui.socket,
            "create_connection",
            side_effect=socket.timeout("timed out"),
        ):
            resultat = self._tester()
        self.assertEqual(resultat["code"], "injoignable")
        self.assertIn("ne répond pas", resultat["message"])
        self.assertEqual(self.enregistre, [])

    def test_nom_introuvable_dit_injoignable(self):
        with mock.patch.object(
            fabsuite_ssh_gui.socket,
            "getaddrinfo",
            side_effect=socket.gaierror("nom introuvable"),
        ):
            resultat = self._tester(host="serveur-inexistant")
        self.assertEqual(resultat["code"], "injoignable")
        self.assertIn("introuvable", resultat["titre"])

    def test_identifiants_refuses(self):
        client = _FauxClientPremierEcran(
            erreur=_ErreurAuthEnvironnement("Authentication failed.")
        )
        self._brancher(client)
        resultat = self._tester()
        self.assertEqual(resultat["code"], "identifiants")
        self.assertTrue(client.ferme)
        self.assertEqual(self.backend.state["host"], "")
        self.assertEqual(self.enregistre, [])

    def test_droits_insuffisants(self):
        client = _FauxClientPremierEcran(sortie=b"NO\n")
        self._brancher(client)
        resultat = self._tester()
        self.assertEqual(resultat["code"], "droits")
        self.assertIn("sudo", resultat["action"])
        self.assertTrue(client.ferme)
        self.assertIsNone(self.backend.client)

    def test_succes_ouvre_la_session_et_garde_l_adresse(self):
        client = _FauxClientPremierEcran()
        self._brancher(client)
        resultat = self._tester()
        self.assertTrue(resultat["ok"])
        self.assertIs(self.backend.client, client)
        self.assertEqual(self.backend.state["host"], "192.168.1.50")
        self.assertEqual(self.backend.state["user"], "fablab")
        self.assertEqual(self.backend.state["target"], "fablab@192.168.1.50")
        self.assertEqual(self.backend.state["run_mode"], "ssh")
        self.assertEqual(self.enregistre[-1]["host"], "192.168.1.50")

    def test_succes_installe_la_cle_et_bascule_sur_elle(self):
        client = _FauxClientPremierEcran(sortie_cle=b"AJOUTEE\n")
        self._brancher(client)
        resultat = self._tester()
        self.assertTrue(resultat["ok"])
        self.assertIn("ce poste a maintenant sa clé", resultat["key_message"])
        self.assertIn("plus de mot de passe", resultat["key_message"])
        self.assertEqual(self.backend.state["auth"], "key")
        self.assertEqual(self.backend.state["key_path"], str(self.cle_privee))
        self.assertEqual(self.backend.state["password"], "")
        self.assertTrue(any("authorized_keys" in c for c in client.commandes))

    def test_cle_deja_presente_le_dit_simplement(self):
        client = _FauxClientPremierEcran(sortie_cle=b"DEJA\n")
        self._brancher(client)
        resultat = self._tester()
        self.assertTrue(resultat["ok"])
        self.assertIn("avait déjà sa clé", resultat["key_message"])
        self.assertIn("plus de mot de passe", resultat["key_message"])
        self.assertEqual(resultat["key_error"], "")
        self.assertEqual(self.backend.state["auth"], "key")

    def test_cle_impossible_garde_le_mot_de_passe_et_la_session(self):
        client = _FauxClientPremierEcran(sortie_cle=b"ERREUR\n")
        self._brancher(client)
        resultat = self._tester()
        self.assertTrue(resultat["ok"])
        self.assertIn("pas confirmé", resultat["key_error"])
        self.assertEqual(self.backend.state["auth"], "password")
        self.assertEqual(self.backend.state["password"], "secret")
        self.assertIs(self.backend.client, client)

    def test_succes_avec_cle_ne_garde_pas_de_mot_de_passe(self):
        client = _FauxClientPremierEcran()
        self._brancher(client)
        resultat = self._tester(
            auth="key", key_path="~/.ssh/id_ed25519", password=""
        )
        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["key_message"], "Ce poste se connecte déjà par sa clé.")
        self.assertEqual(self.backend.state["key_path"], "~/.ssh/id_ed25519")
        self.assertEqual(self.backend.state["password"], "")
        self.assertEqual(client.kwargs["key_filename"], "~/.ssh/id_ed25519")


class PremierEcranConfigTest(unittest.TestCase):
    def setUp(self):
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.config = Path(self.dossier.name) / "config.json"
        self.ancien_chemin = fabsuite_ssh_gui.CONFIG_PATH
        fabsuite_ssh_gui.CONFIG_PATH = self.config
        self.addCleanup(
            lambda: setattr(fabsuite_ssh_gui, "CONFIG_PATH", self.ancien_chemin)
        )

    def test_le_fichier_local_ne_contient_jamais_le_mot_de_passe(self):
        self.backend.state.update(
            {
                "host": "192.168.1.50",
                "user": "fablab",
                "target": "fablab@192.168.1.50",
                "password": "secret-tres-prive",
                "auth": "password",
            }
        )
        self.backend._save_config()
        texte = self.config.read_text(encoding="utf-8")
        donnees = json.loads(texte)
        self.assertEqual(donnees["host"], "192.168.1.50")
        self.assertEqual(donnees["user"], "fablab")
        self.assertNotIn("password", donnees)
        self.assertNotIn("secret-tres-prive", texte)

    def test_l_adresse_relue_evite_le_premier_ecran(self):
        """Le premier ecran ne revient pas quand le serveur est connu."""
        self.config.write_text(
            json.dumps(
                {
                    "host": "192.168.1.50",
                    "user": "fablab",
                    "port": "2222",
                    "auth": "key",
                    "key_path": "~/.ssh/id_ed25519",
                }
            ),
            encoding="utf-8",
        )
        self.backend._load_config()
        self.assertEqual(self.backend.state["host"], "192.168.1.50")
        self.assertEqual(self.backend.state["user"], "fablab")
        self.assertEqual(self.backend.state["port"], "2222")
        self.assertEqual(self.backend.state["key_path"], "~/.ssh/id_ed25519")
        self.assertEqual(self.backend.state["password"], "")

    def _serveur_enregistre(self):
        self.config.write_text(
            json.dumps(
                {
                    "host": "192.168.1.50",
                    "user": "fablab",
                    "target": "fablab@192.168.1.50",
                    "port": "2222",
                    "auth": "key",
                    "key_path": "~/.ssh/id_ed25519",
                    "remote_dir": "/opt/fabsuite",
                    "logs_app": "Fabtrack",
                }
            ),
            encoding="utf-8",
        )

    def test_oublier_le_serveur_efface_l_adresse_du_fichier(self):
        self._serveur_enregistre()
        self.backend._load_config()
        self.backend._log = lambda message: None
        self.backend.disconnect_ssh = lambda silent=False: None

        resultat = self.backend.oublier_serveur()

        self.assertTrue(resultat["ok"])
        for cle in ("host", "user", "target", "key_path", "password"):
            self.assertEqual(resultat["state"][cle], "", cle)
        self.assertEqual(resultat["state"]["port"], "22")
        self.assertEqual(resultat["state"]["auth"], "password")
        donnees = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(donnees["host"], "")
        self.assertEqual(donnees["user"], "")
        self.assertEqual(donnees["target"], "")
        self.assertEqual(donnees["key_path"], "")
        self.assertEqual(donnees["port"], "22")
        self.assertNotIn("password", donnees)
        # Ce qui n'est pas l'identite du serveur reste en place.
        self.assertEqual(donnees["remote_dir"], "/opt/fabsuite")
        self.assertEqual(donnees["logs_app"], "Fabtrack")

    def test_oublier_le_serveur_ramene_le_premier_ecran_au_lancement(self):
        self._serveur_enregistre()
        self.backend._load_config()
        self.backend._log = lambda message: None
        self.backend.disconnect_ssh = lambda silent=False: None
        self.backend.oublier_serveur()

        # Un nouveau lancement relit le fichier : plus d'hote, premier ecran.
        self.backend._load_config()
        self.assertEqual(self.backend.state["host"], "")
        self.assertEqual(self.backend.state["user"], "")
        self.assertEqual(self.backend.state["key_path"], "")


if __name__ == "__main__":
    unittest.main()
