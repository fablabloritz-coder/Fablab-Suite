"""Deux lancements du centre de controle gardent la connexion au serveur.

Ce que le poste garde, et rien de plus : adresse, identifiant, port, chemin de
la cle, mode et preferences. Le mot de passe n'est jamais ecrit, meme hache.

Au lancement suivant, la session se rouvre avec la cle, sans rien taper. Si le
serveur est injoignable, l'ecran le dit en une phrase et ne bloque pas.
"""

import hashlib
import json
import socket
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

# Le backend expose des fonctions Eel : un stub evite le doublon quand le
# module de test cree plusieurs backends dans le meme processus.
if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub

import fabsuite_ssh_gui


class _ErreurAuth(Exception):
    """Remplace paramiko.AuthenticationException."""


class _ErreurSSH(Exception):
    """Remplace paramiko.SSHException."""


class _ErreurHote(Exception):
    """Remplace paramiko.BadHostKeyException."""


class _TransportFictif:
    def set_keepalive(self, secondes):
        pass

    def is_active(self):
        return True


class _FluxFictif:
    """Sortie d'une commande distante : lu une fois, puis ferme."""

    def __init__(self, donnees=b""):
        self.donnees = donnees
        self.channel = self

    def read(self):
        return self.donnees

    def recv_exit_status(self):
        return 0


class _ClientFictif:
    """Client SSH minimal : garde les parametres, refuse si demande."""

    def __init__(self, erreur=None):
        self.erreur = erreur
        self.kwargs = {}
        self.commandes = []
        self.ferme = False

    def set_missing_host_key_policy(self, politique):
        pass

    def connect(self, **kwargs):
        self.kwargs = kwargs
        if self.erreur is not None:
            raise self.erreur

    def get_transport(self):
        return _TransportFictif()

    def exec_command(self, commande, timeout=None):
        self.commandes.append(commande)
        if "test -w" in commande:
            return _FluxFictif(), _FluxFictif(b"OK\n"), _FluxFictif()
        if "authorized_keys" in commande:
            return _FluxFictif(), _FluxFictif(b"AJOUTEE\n"), _FluxFictif()
        return _FluxFictif(), _FluxFictif(b"/home/fablab\n"), _FluxFictif()

    def close(self):
        self.ferme = True


class PersistanceConnexionTest(unittest.TestCase):
    """Le meme dossier de preferences sert aux deux lancements."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.addCleanup(self.dossier.cleanup)
        self.maison = Path(self.dossier.name)
        self.cle = self.maison / ".ssh" / "fabsuite_ed25519"
        self.cle.parent.mkdir(parents=True, exist_ok=True)
        self.cle.write_bytes(b"cle-privee-de-test")

        self.ancien_chemin = fabsuite_ssh_gui.CONFIG_PATH
        fabsuite_ssh_gui.CONFIG_PATH = self.maison / ".fabsuite_ssh_gui.json"
        self.addCleanup(
            lambda: setattr(fabsuite_ssh_gui, "CONFIG_PATH", self.ancien_chemin)
        )
        self.ancien_paramiko = fabsuite_ssh_gui.paramiko
        self.addCleanup(
            lambda: setattr(fabsuite_ssh_gui, "paramiko", self.ancien_paramiko)
        )

        self.alertes = []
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

    # ─── Outils ───

    def _backend(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend._log = lambda message: None
        backend._show_alert = lambda titre, message: self.alertes.append((titre, message))
        backend._set_connection_status = lambda texte: None
        backend._refresh_actions_state = lambda: None
        backend._exec_remote_simple = lambda commande: "/home/fablab\n"
        backend.disconnect_ssh = lambda silent=False: None
        backend._cle_locale = lambda: (self.cle, "ssh-ed25519 AAAAC3NZA test")
        return backend

    def _brancher_paramiko(self, client):
        fabsuite_ssh_gui.paramiko = types.SimpleNamespace(
            SSHClient=lambda: client,
            AutoAddPolicy=lambda: "policy",
            AuthenticationException=_ErreurAuth,
            SSHException=_ErreurSSH,
            BadHostKeyException=_ErreurHote,
        )

    def _premier_lancement(self, mot_de_passe="secret-du-serveur"):
        """Connexion guidee : mot de passe, puis la cle du poste est posee."""
        client = _ClientFictif()
        self._brancher_paramiko(client)
        backend = self._backend()
        resultat = backend.test_ssh_connection(
            "192.168.1.50", "fablab", "22", "password", mot_de_passe, str(self.cle)
        )
        self.assertTrue(resultat["ok"], resultat)
        return backend

    # ─── Tests ───

    def test_deux_lancements_gardent_le_serveur_et_rouvrent_la_session(self):
        premier = self._premier_lancement()
        self.assertEqual(premier.state["auth"], "key")
        self.assertEqual(premier.state["password"], "")

        second = self._backend()
        self.assertEqual(second.state["host"], "192.168.1.50")
        self.assertEqual(second.state["user"], "fablab")
        self.assertEqual(second.state["port"], "22")
        self.assertEqual(second.state["auth"], "key")
        self.assertEqual(second.state["key_path"], str(self.cle))
        self.assertEqual(second.state["run_mode"], "ssh")

        client = _ClientFictif()
        self._brancher_paramiko(client)
        resultat = second.demarrer_connexion()

        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["raison"], "connecte")
        self.assertIs(second.client, client)
        # La cle seule suffit : aucun mot de passe n'est transmis.
        self.assertEqual(client.kwargs["key_filename"], str(self.cle))
        self.assertNotIn("password", client.kwargs)
        self.assertNotIn("passphrase", client.kwargs)
        self.assertEqual(self.alertes, [])

    def test_le_mot_de_passe_du_compte_reste_en_memoire_pour_sudo(self):
        mot_de_passe = "secret-du-serveur"
        backend = self._premier_lancement(mot_de_passe=mot_de_passe)

        # L'etat public et le fichier ne gardent rien, mais la session peut
        # essayer ce mot de passe une fois pour sudo si le champ Sudo est vide.
        self.assertEqual(backend.state["password"], "")
        self.assertEqual(backend._session_account_password, mot_de_passe)
        self.assertEqual(backend._mot_de_passe_sudo(), (mot_de_passe, "compte"))
        self.assertEqual(backend.state["sudo_password"], "")
        texte = fabsuite_ssh_gui.CONFIG_PATH.read_text(encoding="utf-8")
        donnees = json.loads(texte)
        self.assertNotIn(mot_de_passe, texte)
        self.assertNotIn("password", donnees)
        self.assertNotIn("sudo_password", donnees)

        backend.state["sudo_password"] = "sudo-autre"
        self.assertEqual(backend._mot_de_passe_sudo(), ("sudo-autre", "sudo"))

    def test_connexion_automatique_reactive_les_boutons_ssh(self):
        # Au lancement, la session se rouvre par `demarrer_connexion`, hors
        # `_run_async` : le backend doit quand meme pousser l'etat des boutons,
        # sinon la carte Entretien et les autres boutons SSH restent grises.
        self._premier_lancement()
        second = self._backend()
        poussees = []
        second._set_actions_enabled = lambda enabled: poussees.append(bool(enabled))
        second._refresh_actions_state = lambda: second._set_actions_enabled(
            second._compute_actions_enabled()
        )
        self._brancher_paramiko(_ClientFictif())

        resultat = second.demarrer_connexion()

        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(poussees, [True])

    def test_le_fichier_est_prive_et_ne_contient_aucun_mot_de_passe(self):
        mot_de_passe = "secret-du-serveur"
        self._premier_lancement(mot_de_passe=mot_de_passe)
        chemin = fabsuite_ssh_gui.CONFIG_PATH
        texte = chemin.read_text(encoding="utf-8")
        donnees = json.loads(texte)

        self.assertEqual(stat.S_IMODE(chemin.stat().st_mode), 0o600)
        self.assertEqual(donnees["host"], "192.168.1.50")
        self.assertEqual(donnees["user"], "fablab")
        self.assertEqual(donnees["key_path"], str(self.cle))
        for interdit in ("password", "passphrase", "mot_de_passe", "secret"):
            self.assertNotIn(interdit, donnees)
        # Ni en clair, ni hache : aucun condensat du mot de passe.
        self.assertNotIn(mot_de_passe, texte)
        for condensat in (
            hashlib.sha256(mot_de_passe.encode()).hexdigest(),
            hashlib.md5(mot_de_passe.encode()).hexdigest(),
            hashlib.sha1(mot_de_passe.encode()).hexdigest(),
        ):
            self.assertNotIn(condensat, texte)

    def test_sans_cle_le_mot_de_passe_est_redemande_sans_reseau(self):
        chemin = fabsuite_ssh_gui.CONFIG_PATH
        chemin.write_text(
            json.dumps(
                {
                    "host": "192.168.1.50",
                    "user": "fablab",
                    "port": "22",
                    "auth": "password",
                    "key_path": "",
                    "run_mode": "ssh",
                }
            ),
            encoding="utf-8",
        )
        backend = self._backend()
        self.assertEqual(backend.state["host"], "192.168.1.50")

        def interdit():
            raise AssertionError("aucune connexion ne doit partir sans cle")

        fabsuite_ssh_gui.paramiko = types.SimpleNamespace(
            SSHClient=interdit, AutoAddPolicy=lambda: "policy"
        )
        resultat = backend.demarrer_connexion()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["raison"], "mot-de-passe-requis")
        self.assertEqual(resultat["host"], "192.168.1.50")
        self.assertEqual(backend.state["password"], "")

    def test_cle_absente_dit_quoi_faire_sans_reseau(self):
        chemin = fabsuite_ssh_gui.CONFIG_PATH
        manquante = self.maison / ".ssh" / "absente"
        chemin.write_text(
            json.dumps(
                {
                    "host": "192.168.1.50",
                    "user": "fablab",
                    "auth": "key",
                    "key_path": str(manquante),
                    "run_mode": "ssh",
                }
            ),
            encoding="utf-8",
        )
        backend = self._backend()

        def interdit():
            raise AssertionError("aucune connexion ne doit partir sans fichier de cle")

        fabsuite_ssh_gui.paramiko = types.SimpleNamespace(
            SSHClient=interdit, AutoAddPolicy=lambda: "policy"
        )
        resultat = backend.demarrer_connexion()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["raison"], "cle-absente")

    def test_serveur_injoignable_ne_bloque_pas_et_garde_l_adresse(self):
        self._premier_lancement()
        second = self._backend()
        client = _ClientFictif(erreur=socket.timeout("timed out"))
        self._brancher_paramiko(client)

        resultat = second.demarrer_connexion()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["raison"], "injoignable")
        self.assertEqual(resultat["host"], "192.168.1.50")
        self.assertEqual(resultat["user"], "fablab")
        self.assertIn("ne répond pas", resultat["detail"])
        # Au lancement, pas de fenetre d'alerte : l'ecran dit une phrase.
        self.assertEqual(self.alertes, [])
        self.assertEqual(second.state["host"], "192.168.1.50")
        self.assertTrue(fabsuite_ssh_gui.CONFIG_PATH.exists())

    def test_cle_refusee_redemande_le_mot_de_passe(self):
        self._premier_lancement()
        second = self._backend()
        client = _ClientFictif(erreur=_ErreurAuth("Authentication failed."))
        self._brancher_paramiko(client)

        resultat = second.demarrer_connexion()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["raison"], "cle-refusee")
        self.assertEqual(resultat["code"], "identifiants")
        self.assertEqual(self.alertes, [])
        # L'adresse et la cle restent gardees : rien n'est efface.
        self.assertEqual(second.state["key_path"], str(self.cle))

    def test_mode_local_ne_tente_aucune_connexion(self):
        self._premier_lancement()
        second = self._backend()
        second.state["run_mode"] = "local"

        def interdit():
            raise AssertionError("le mode local ne se connecte pas")

        fabsuite_ssh_gui.paramiko = types.SimpleNamespace(
            SSHClient=interdit, AutoAddPolicy=lambda: "policy"
        )
        resultat = second.demarrer_connexion()

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["raison"], "mode-local")


class _ConnexionFictive:
    """Socket de test : accepte puis se referme."""

    def __enter__(self):
        return self

    def __exit__(self, *arguments):
        return False


ROOT = Path(__file__).resolve().parent.parent
DRIVER = ROOT / "tests" / "js" / "persistance_connexion_check.js"


def _node():
    import shutil

    return shutil.which("node")


@unittest.skipUnless(_node(), "node introuvable : test de l'ecran ignore")
class EcranConnexionJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import subprocess

        proc = subprocess.run(
            [_node(), str(DRIVER), str(ROOT / "web" / "js" / "app.js")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(
                "le pilote JS de la connexion a echoue (code %s) :\n%s"
                % (proc.returncode, proc.stderr)
            )
        cls.mesures = json.loads(proc.stdout)["scenarios"]

    def test_relance_connectee_sans_rien_taper(self):
        mesure = self.mesures["relance_connecte"]
        self.assertEqual(mesure["appels"], 1)
        self.assertIn("Connecté à fablab@192.168.1.50", mesure["ligne"])
        self.assertTrue(mesure["boutonCache"])
        self.assertTrue(mesure["premierEcranCache"])
        self.assertEqual(mesure["adresse"], "fablab@192.168.1.50")
        self.assertEqual(mesure["mode"], "ssh")
        # La carte du mode simple montre l'adresse et la cle du poste.
        self.assertIn("fablab@192.168.1.50", mesure["carteServeur"])
        self.assertIn("fabsuite_ed25519", mesure["carteCle"])

    def test_serveur_injoignable_dit_une_phrase_et_propose_reconnecter(self):
        mesure = self.mesures["injoignable"]
        self.assertIn("Serveur injoignable", mesure["ligne"])
        self.assertIn("fablab@192.168.1.50", mesure["ligne"])
        self.assertFalse(mesure["boutonCache"])
        self.assertEqual(mesure["bouton"], "Se reconnecter")
        # L'ecran ne bloque pas : le premier ecran plein reste ferme.
        self.assertTrue(mesure["premierEcranCache"])

    def test_mot_de_passe_manquant_propose_se_connecter(self):
        mesure = self.mesures["mot_de_passe"]
        self.assertIn("mot de passe", mesure["ligne"])
        self.assertFalse(mesure["boutonCache"])
        self.assertEqual(mesure["bouton"], "Se connecter")

    def test_bouton_se_connecter_ouvre_le_formulaire_rempli(self):
        mesure = self.mesures["formulaire"]
        self.assertTrue(mesure["premierEcranVisible"])
        self.assertTrue(mesure["vueConnexionVisible"])
        self.assertTrue(mesure["motDePasseChoisi"])
        self.assertEqual(mesure["hote"], "192.168.1.50")
        self.assertEqual(mesure["identifiant"], "fablab")
        self.assertEqual(mesure["motDePasse"], "")

    def test_connexion_faite_a_la_main_met_la_ligne_a_jour(self):
        mesure = self.mesures["connexion_manuelle"]
        self.assertIn("Connecté à fablab@192.168.1.50", mesure["ligne"])
        self.assertTrue(mesure["boutonCache"])

    def test_deconnexion_garde_l_adresse_et_propose_reconnecter(self):
        mesure = self.mesures["deconnexion"]
        self.assertIn("La session est fermée", mesure["ligne"])
        self.assertIn("fablab@192.168.1.50", mesure["ligne"])
        self.assertFalse(mesure["boutonCache"])
        self.assertEqual(mesure["bouton"], "Se reconnecter")

    def test_une_seule_tentative_par_lancement(self):
        mesure = self.mesures["une_tentative"]
        self.assertEqual(mesure["appels"], 1)

    def test_mode_local_ne_tente_pas(self):
        mesure = self.mesures["mode_local"]
        self.assertEqual(mesure["appels"], 0)
        self.assertEqual(mesure["ligne"], "")

    def test_le_canal_du_lanceur_reste_visible_apres_deconnexion(self):
        mesure = self.mesures["lanceur"]
        self.assertEqual(mesure["canal"], "Canal bêta (lanceur)")
        self.assertIn("Interface 2.70 utilisée", mesure["note"])
        self.assertIn("bêta", mesure["note"])
        self.assertIn("téléchargée à chaque lancement", mesure["note"])
        self.assertNotIn("cache", mesure["note"])
        self.assertNotIn("copie locale", mesure["note"])
        # Une deconnexion ne remet pas « Canal non lu » a la place.
        mesure = self.mesures["lanceur_deconnecte"]
        self.assertEqual(mesure["canal"], "Canal bêta (lanceur)")
        self.assertIn("Interface 2.70 utilisée", mesure["note"])

    def test_hors_ligne_le_message_dit_interface_locale_non_verifiee(self):
        mesure = self.mesures["lanceur_hors_ligne"]
        self.assertEqual(mesure["canal"], "Canal bêta (lanceur)")
        self.assertIn("Pas de réseau", mesure["note"])
        self.assertIn("interface locale 2.45 utilisée", mesure["note"])
        self.assertIn("non vérifiée", mesure["note"])
        self.assertTrue(mesure["alerte"])

    def test_connexion_reussie_met_la_carte_a_jour(self):
        mesure = self.mesures["connexion_reussie_carte"]
        self.assertIn("fablab@192.168.1.65", mesure["carteServeur"])
        self.assertIn("fabsuite_ed25519", mesure["carteCle"])
        self.assertNotIn("Aucun serveur", mesure["carteServeur"])

    def test_lancement_montre_l_indicateur_et_chaque_etape(self):
        mesure = self.mesures["lancement_attente"]
        self.assertEqual(mesure["ligne"], "Connexion au serveur…")
        self.assertEqual(mesure["carte"], "Connexion au serveur…")
        self.assertTrue(mesure["indicateurLigne"])
        self.assertTrue(mesure["indicateurCarte"])
        mesure = self.mesures["lancement_verification"]
        self.assertEqual(mesure["ligne"], "Vérification de la suite…")
        self.assertTrue(mesure["indicateurLigne"])
        self.assertTrue(mesure["indicateurCarte"])
        mesure = self.mesures["lancement_fini"]
        self.assertIn("Connecté à fablab@192.168.1.50", mesure["ligne"])
        self.assertIn("Connecté à fablab@192.168.1.50", mesure["carte"])
        self.assertFalse(mesure["indicateurLigne"])
        self.assertFalse(mesure["indicateurCarte"])

    def test_echec_arrete_l_indicateur(self):
        for nom in (
            "echec_injoignable",
            "echec_mot_de_passe",
            "echec_cle_refusee",
            "echec_exception",
        ):
            mesure = self.mesures[nom]
            self.assertFalse(mesure["indicateurLigne"], nom)
            self.assertFalse(mesure["indicateurCarte"], nom)
        self.assertIn("Serveur injoignable", self.mesures["echec_injoignable"]["ligne"])
        self.assertEqual(
            self.mesures["echec_injoignable"]["bouton"], "Se reconnecter"
        )
        self.assertEqual(
            self.mesures["echec_mot_de_passe"]["bouton"], "Se connecter"
        )
        self.assertIn("mot de passe", self.mesures["echec_mot_de_passe"]["ligne"])
        self.assertIn("clé", self.mesures["echec_cle_refusee"]["ligne"])
        self.assertIn("Serveur injoignable", self.mesures["echec_exception"]["ligne"])

    def test_un_backend_muet_arrete_l_indicateur(self):
        self.assertTrue(self.mesures["muet_avant"]["indicateur"])
        self.assertFalse(self.mesures["muet_apres"]["indicateur"])
        self.assertFalse(self.mesures["muet_apres"]["indicateurCarte"])
        self.assertIn("Connecté à", self.mesures["muet_apres"]["ligne"])

    def test_une_reponse_tardive_ne_rallume_pas_l_indicateur(self):
        mesure = self.mesures["reponse_tardive"]
        self.assertIn("Serveur injoignable", mesure["ligne"])
        self.assertFalse(mesure["indicateurLigne"])

    def test_mouvement_reduit_affiche_le_texte(self):
        mesure = self.mesures["mouvement_reduit"]
        self.assertTrue(mesure["indicateurLigne"])
        self.assertEqual(mesure["texte"], "en cours…")
        self.assertTrue(mesure["statique"])

    def test_indicateur_sur_le_bouton_pendant_une_action(self):
        self.assertTrue(self.mesures["action_bouton"]["classe"])
        self.assertEqual(self.mesures["action_bouton"]["aria"], "true")
        self.assertFalse(self.mesures["action_bouton_fin"]["classe"])
        self.assertEqual(self.mesures["action_bouton_fin"]["aria"], "false")

    def test_le_mode_simple_propose_la_connexion(self):
        """Meme en mode local garde, « Se connecter » ouvre l'ecran rempli."""
        mesure = self.mesures["connexion_simple"]
        self.assertIn("fablab@192.168.1.50", mesure["carteServeur"])
        self.assertIn("fabsuite_ed25519", mesure["carteCle"])
        self.assertTrue(mesure["premierEcranVisible"])
        self.assertTrue(mesure["vueConnexionVisible"])
        self.assertEqual(mesure["hote"], "192.168.1.50")
        self.assertEqual(mesure["identifiant"], "fablab")
        self.assertTrue(mesure["cleChoisie"])
        self.assertEqual(mesure["motDePasse"], "")


if __name__ == "__main__":
    unittest.main()
