"""Tests : page de secours locale des postes kiosque (scripts/poste_secours.py).

Couvre le contenu et les couleurs d'identite de la page, le serveur local
(127.0.0.1 uniquement, en-tetes de securite, aucune fuite), la logique de
nouvel essai (Surveillance, decision du navigateur kiosque), la copie locale
et les fichiers .bat de lancement FabBoard et PretGo.
"""

import http.client
import json
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from scripts import poste_secours as ps

ROOT = Path(__file__).resolve().parent.parent

COULEURS_ATTENDUES = {
    "fabhome": ("#f9dd70", "#a16207"),
    "fabtrack": ("#8FD9B6", "#0E7C5A"),
    "pretgo": ("#75c4ed", "#0369a1"),
    "fabboard": ("#caade5", "#6b21a8"),
    "fabinventory": ("#fea087", "#9a3412"),
}


class ApplicationsTest(unittest.TestCase):
    def test_cinq_applications_avec_leur_identite(self):
        self.assertEqual(set(ps.APPS), set(COULEURS_ATTENDUES))
        ports = []
        for cle, (clair, fort) in COULEURS_ATTENDUES.items():
            infos = ps.APPS[cle]
            self.assertEqual(infos["accent_clair"], clair, cle)
            self.assertEqual(infos["accent_fort"], fort, cle)
            self.assertTrue(infos["nom"], cle)
            self.assertTrue(infos["emoji"], cle)
            self.assertRegex(infos["texte_pastille"], r"^#[0-9a-fA-F]{6}$")
            ports.append(infos["port_secours"])
        self.assertEqual(len(ports), len(set(ports)), "un port local distinct par application")

    def test_page_de_secours_contient_nom_couleurs_et_message(self):
        for cle in ps.APPS:
            with self.subTest(app=cle):
                infos = ps.APPS[cle]
                page = ps.page_secours(cle, 5)
                self.assertIn('<html lang="fr">', page)
                self.assertIn('name="viewport"', page)
                self.assertIn(f'<title>Secours — {infos["nom"]}</title>', page)
                self.assertIn(f'data-app="{cle}"', page)
                self.assertIn(infos["nom"], page)
                self.assertIn(infos["emoji"], page)
                self.assertIn(infos["accent_clair"], page)
                self.assertIn(infos["accent_fort"], page)
                self.assertIn(infos["texte_pastille"], page)
                self.assertIn("Serveur injoignable.", page)
                self.assertIn("Nouvel essai…", page)
                self.assertIn("Nouvel essai toutes les 5 s", page)
                self.assertIn("Écran de secours local", page)
                # Nouvel essai regulier et retour automatique, sans touche a presser.
                self.assertIn("fetch('/etat', { cache: 'no-store' })", page)
                self.assertIn("window.location.replace('/ouvrir')", page)
                self.assertIn("window.setTimeout(essayer, delai)", page)
                self.assertIn("prefers-reduced-motion", page)

    def test_page_sans_ressource_externe_ni_secret(self):
        for cle in ps.APPS:
            with self.subTest(app=cle):
                page = ps.page_secours(cle, 5)
                self.assertNotIn("http://", page)
                self.assertNotIn("https://", page)
                self.assertNotIn("<script src", page)
                self.assertNotIn("<link", page)
                self.assertNotIn("<img", page)
                self.assertNotIn("@import", page)
                minuscule = page.lower()
                for mot in ("token", "password", "mot de passe", "secret", "csrf", "keycloak"):
                    self.assertNotIn(mot, minuscule)
                self.assertNotIn("{{", page)
                self.assertNotIn("}}", page)

    def test_fabtrack_garde_le_vert(self):
        page = ps.page_secours("fabtrack", 5)
        self.assertIn("#8FD9B6", page)
        self.assertIn("#0E7C5A", page)
        self.assertIn("FabTrack", page)

    def test_intervalle_affecte_le_compteur(self):
        page = ps.page_secours("pretgo", 12.4)
        self.assertIn("Nouvel essai toutes les 12 s", page)
        self.assertIn("var secondes = 12;", page)


class AdressesTest(unittest.TestCase):
    def test_url_sante_utilise_originee_et_chemin_standard(self):
        self.assertEqual(
            ps.url_sante("http://servlefchr:5580/ecran/2?x=1"),
            "http://servlefchr:5580/api/fabsuite/health",
        )
        self.assertEqual(
            ps.url_sante(" https://fablab.example/board/ "),
            "https://fablab.example/api/fabsuite/health",
        )

    def test_valider_url_refuse_ce_qui_n_est_pas_http_sans_identifiants(self):
        for mauvaise in (
            "",
            "fc",
            "ftp://serveur/appli",
            "javascript:alert(1)",
            "http://utilisateur:motdepasse@serveur:5580/",
            "http://serveur:5580/\x00",
            "http://serveur:5580/ avec espace",
            "http://serveur:5580/écran/2/",
        ):
            with self.subTest(url=mauvaise):
                with self.assertRaises(ValueError):
                    ps.valider_url(mauvaise)


class _ServeurSonde(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):  # noqa: N802
        self.server.dernier_chemin = self.path
        corps = b"{}"
        self.send_response(self.server.code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


class VerifierServeurTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.serveur = ThreadingHTTPServer(("127.0.0.1", 0), _ServeurSonde)
        cls.serveur.code = 200
        cls.port = cls.serveur.server_address[1]
        cls.fil = threading.Thread(target=cls.serveur.serve_forever, daemon=True)
        cls.fil.start()

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()
        cls.fil.join(timeout=2)

    def test_serveur_qui_repond_meme_401_ou_403(self):
        # Le serveur repond : 2xx, 3xx, 401, 403, 404 comptent comme joignable.
        for code in (200, 401, 403, 404):
            with self.subTest(code=code):
                self.serveur.code = code
                self.assertTrue(ps.verifier_serveur(f"http://127.0.0.1:{self.port}/", timeout=2))
        self.assertEqual(self.serveur.dernier_chemin, "/api/fabsuite/health")

    def test_erreur_serveur_ou_port_ferme_est_injoignable(self):
        for code in (500, 503):
            with self.subTest(code=code):
                self.serveur.code = code
                self.assertFalse(ps.verifier_serveur(f"http://127.0.0.1:{self.port}/", timeout=2))
        self.serveur.code = 200
        libre = socket.socket()
        libre.bind(("127.0.0.1", 0))
        port_ferme = libre.getsockname()[1]
        libre.close()
        self.assertFalse(ps.verifier_serveur(f"http://127.0.0.1:{port_ferme}/", timeout=1))

    def test_exception_reseau_est_injoignable(self):
        def tomber(*_args, **_kwargs):
            raise OSError("reseau coupe")

        self.assertFalse(
            ps.verifier_serveur("http://127.0.0.1:1/", timeout=1, ouvrir=tomber)
        )


class HorlogeFactice:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class SurveillanceTest(unittest.TestCase):
    def test_suite_des_evenements_et_compteur_d_essais(self):
        reponses = iter([False, False, True, True, False, False, True])
        horloge = HorlogeFactice()
        surveillance = ps.Surveillance(lambda: next(reponses), intervalle=5, horloge=horloge)

        evenements = [surveillance.sonder_maintenant() for _ in range(7)]
        self.assertEqual(
            evenements,
            [
                "premier_hors_ligne",
                "stable_hors_ligne",
                "retour",
                "stable_en_ligne",
                "tombe",
                "stable_hors_ligne",
                "retour",
            ],
        )
        self.assertEqual(surveillance.essais, 7)
        self.assertTrue(surveillance.en_ligne)
        self.assertEqual(surveillance.dernier_essai, 100.0)

    def test_intervalle_regulier_et_delai_restant(self):
        horloge = HorlogeFactice()
        surveillance = ps.Surveillance(lambda: False, intervalle=4, horloge=horloge)
        self.assertEqual(surveillance.delai_restant(), 0.0)

        self.assertEqual(surveillance.sonder_maintenant(), "premier_hors_ligne")
        self.assertEqual(surveillance.delai_restant(), 4.0)
        horloge.t = 102.5
        self.assertEqual(surveillance.delai_restant(), 1.5)
        horloge.t = 200.0
        self.assertEqual(surveillance.delai_restant(), 0.0)
        # L'essai suivant repart et fixe un nouveau rendez-vous.
        self.assertEqual(surveillance.sonder_maintenant(), "stable_hors_ligne")
        self.assertEqual(surveillance.delai_restant(), 4.0)

    def test_une_exception_de_sonde_compte_comme_hors_ligne(self):
        def tomber():
            raise RuntimeError("boum")

        surveillance = ps.Surveillance(tomber, intervalle=1)
        self.assertEqual(surveillance.sonder_maintenant(), "premier_hors_ligne")
        self.assertFalse(surveillance.en_ligne)

    def test_attendre_s_arrete_des_que_l_arret_est_demande(self):
        surveillance = ps.Surveillance(lambda: False, intervalle=5)
        surveillance.sonder_maintenant()
        arret = threading.Event()
        arret.set()
        self.assertFalse(surveillance.attendre(arret))

        # Sans arret, l'attente dure jusqu'au prochain essai puis rend la main.
        surveillance = ps.Surveillance(lambda: False, intervalle=0.2)
        surveillance.sonder_maintenant()
        self.assertTrue(surveillance.attendre(threading.Event()))
        self.assertEqual(surveillance.essais, 1)


class ActionNavigateurTest(unittest.TestCase):
    def test_navigateur_absent_est_toujours_lance(self):
        for evenement in (
            "premier_hors_ligne", "premier_en_ligne", "tombe", "retour",
            "stable_hors_ligne", "stable_en_ligne",
        ):
            with self.subTest(evenement=evenement):
                self.assertEqual(ps.action_navigateur(evenement, False), "lancer")

    def test_serveur_qui_tombe_relance_le_navigateur(self):
        self.assertEqual(ps.action_navigateur("tombe", True), "relancer")

    def test_retour_du_serveur_laisse_la_page_revenir_d_elle_meme(self):
        for evenement in (
            "retour", "premier_hors_ligne", "premier_en_ligne",
            "stable_hors_ligne", "stable_en_ligne",
        ):
            with self.subTest(evenement=evenement):
                self.assertEqual(ps.action_navigateur(evenement, True), "aucune")


class _FauxProcessus:
    def __init__(self, code=None):
        self.code = code
        self.pid = 4242
        self.termine = False
        self.tue = False

    def poll(self):
        return self.code

    def terminate(self):
        self.termine = True
        self.code = 0

    def kill(self):
        self.tue = True
        self.code = -9

    def wait(self, timeout=None):
        return self.code


class NavigateurKiosqueTest(unittest.TestCase):
    def test_commande_kiosque_plein_ecran_avec_profil_dedie(self):
        commande = ps.commande_kiosque("/usr/bin/msedge", "http://127.0.0.1:5589/", "/tmp/profil")
        self.assertEqual(commande[0], "/usr/bin/msedge")
        self.assertIn("--kiosk", commande)
        self.assertIn("--user-data-dir=/tmp/profil", commande)
        self.assertEqual(commande[-1], "http://127.0.0.1:5589/")

    def test_lancer_surveiller_et_arreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            profils = Path(tmp) / "profil"
            lancements = []
            processus = _FauxProcessus()

            def faux_lanceur(commande, **options):
                lancements.append((commande, options))
                return processus

            navigateur = ps.NavigateurKiosque(
                "http://127.0.0.1:5589/", "fabboard", navigateur="/fake/msedge",
                dossier_profil=profils, lanceur=faux_lanceur,
            )
            self.assertFalse(navigateur.actif())
            navigateur.lancer()
            self.assertTrue(navigateur.actif())
            self.assertTrue(profils.is_dir())
            commande, options = lancements[0]
            self.assertIn("--kiosk", commande)
            self.assertEqual(commande[-1], "http://127.0.0.1:5589/")
            self.assertIn("start_new_session", options)

            # Un second lancer pendant que le navigateur vit ne double rien.
            navigateur.lancer()
            self.assertEqual(len(lancements), 1)

            navigateur.arreter()
            self.assertTrue(processus.termine)
            self.assertFalse(navigateur.actif())

            # Une fois le navigateur ferme, il peut etre relance.
            processus2 = _FauxProcessus()
            navigateur._lanceur = lambda commande, **options: processus2
            navigateur.lancer()
            self.assertTrue(navigateur.actif())
            self.assertEqual(navigateur._processus, processus2)

    def test_navigateur_introuvable_donne_un_message_clair(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(ps, "trouver_navigateur", return_value=None):
                navigateur = ps.NavigateurKiosque(
                    "http://127.0.0.1:5589/", "fabboard", dossier_profil=Path(tmp) / "p"
                )
                self.assertIsNone(navigateur.executable())
                with self.assertRaises(RuntimeError) as erreur:
                    navigateur.lancer()
                self.assertIn("Navigateur introuvable", str(erreur.exception))

    def test_profil_par_defaut_dans_localappdata(self):
        with mock.patch.dict("os.environ", {"LOCALAPPDATA": r"C:\Users\poste\AppData\Local"}):
            chemin = ps.dossier_profil_par_defaut("pretgo")
        self.assertEqual(chemin.name, "kiosque-pretgo")
        self.assertEqual(chemin.parent.name, "FabSuite")


class ServeurLocalTest(unittest.TestCase):
    URL_APP = "http://127.0.0.1:9/fabboard/?x=1"

    def setUp(self):
        self.etat = ps.EtatLocal("fabboard", 5)
        self.serveur = ps.creer_serveur("fabboard", self.URL_APP, 0, self.etat, 5)
        self.port = self.serveur.port
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()
        self.addCleanup(self._arreter)

    def _arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        self.fil.join(timeout=2)

    def _requete(self, methode, chemin):
        connexion = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connexion.request(methode, chemin)
            reponse = connexion.getresponse()
            corps = reponse.read()
            return reponse.status, dict(reponse.getheaders()), corps
        finally:
            connexion.close()

    def test_le_serveur_ecoute_seulement_la_boucle_locale(self):
        self.assertEqual(self.serveur.server_address[0], "127.0.0.1")

    def test_page_et_entetes_de_securite(self):
        statut, entetes, corps = self._requete("GET", "/")
        self.assertEqual(statut, 200)
        self.assertEqual(corps.decode("utf-8"), ps.page_secours("fabboard", 5))
        self.assertEqual(entetes["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(entetes["Cache-Control"], "no-store")
        self.assertEqual(entetes["X-Content-Type-Options"], "nosniff")
        self.assertEqual(entetes["Referrer-Policy"], "no-referrer")
        self.assertEqual(entetes["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'none'", entetes["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", entetes["Content-Security-Policy"])
        self.assertEqual(int(entetes["Content-Length"]), len(corps))

    def test_etat_json_sans_adresse_ni_secret(self):
        statut, entetes, corps = self._requete("GET", "/etat")
        self.assertEqual(statut, 200)
        self.assertEqual(entetes["Content-Type"], "application/json; charset=utf-8")
        donnees = json.loads(corps)
        self.assertEqual(
            donnees,
            {"app": "fabboard", "nom": "FabBoard", "en_ligne": False, "essais": 0, "intervalle": 5.0},
        )
        self.assertNotIn(b"http://", corps)
        self.assertNotIn(b"url", corps.lower())

        self.etat.maj(True, 4)
        statut, _entetes, corps = self._requete("GET", "/etat")
        self.assertEqual(statut, 200)
        donnees = json.loads(corps)
        self.assertTrue(donnees["en_ligne"])
        self.assertEqual(donnees["essais"], 4)

    def test_ouvrir_ne_redirige_vers_l_application_que_si_en_ligne(self):
        statut, entetes, _corps = self._requete("GET", "/ouvrir")
        self.assertEqual(statut, 302)
        self.assertEqual(entetes["Location"], "/")

        self.etat.maj(True, 1)
        statut, entetes, _corps = self._requete("GET", "/ouvrir")
        self.assertEqual(statut, 302)
        self.assertEqual(entetes["Location"], self.URL_APP)

        # Aucune redirection ouverte : le parametre url est ignore.
        statut, entetes, _corps = self._requete("GET", "/ouvrir?url=http://exemple.invalid/")
        self.assertEqual(statut, 302)
        self.assertEqual(entetes["Location"], self.URL_APP)

    def test_routes_inconnues_et_methodes_refusees(self):
        statut, _entetes, _corps = self._requete("GET", "/autre")
        self.assertEqual(statut, 404)
        statut, _entetes, corps = self._requete("GET", "/favicon.ico")
        self.assertEqual(statut, 204)
        self.assertEqual(corps, b"")
        statut, entetes, _corps = self._requete("POST", "/")
        self.assertEqual(statut, 405)
        self.assertEqual(entetes["Allow"], "GET, HEAD")
        statut, entetes, corps = self._requete("HEAD", "/")
        self.assertEqual(statut, 200)
        self.assertEqual(corps, b"")
        self.assertGreater(int(entetes["Content-Length"]), 0)

    def test_copie_locale_et_manifeste(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = ps.ecrire_page_locale(tmp, "fabboard", 5, 5589)
            self.assertEqual(page.name, "fabboard.html")
            self.assertEqual(page.read_text(encoding="utf-8"), ps.page_secours("fabboard", 5))
            manifeste = json.loads((Path(tmp) / "secours.json").read_text(encoding="utf-8"))
            self.assertEqual(manifeste["app"], "fabboard")
            self.assertEqual(manifeste["nom"], "FabBoard")
            self.assertEqual(manifeste["fichier"], "fabboard.html")
            self.assertEqual(manifeste["adresse_locale"], "http://127.0.0.1:5589/")
            self.assertEqual(manifeste["intervalle_s"], 5.0)
            self.assertNotIn("token", json.dumps(manifeste).lower())


class FauxNavigateur:
    def __init__(self):
        self.actif_maintenant = False
        self.lancements = 0
        self.arrets = 0

    def actif(self):
        return self.actif_maintenant

    def lancer(self):
        self.lancements += 1
        self.actif_maintenant = True

    def arreter(self):
        self.arrets += 1
        self.actif_maintenant = False


class PosteSecoursTest(unittest.TestCase):
    def _poste(self, reponses, navigateur, dossier=None):
        self.etat = ps.EtatLocal("fabboard", 5)
        serveur = ps.creer_serveur("fabboard", "http://127.0.0.1:9/fabboard/", 0, self.etat, 5)
        self.addCleanup(serveur.server_close)
        reponses = iter(reponses)
        poste = ps.PosteSecours(
            "fabboard", "http://127.0.0.1:9/fabboard/",
            verifier=lambda: next(reponses), serveur=serveur, navigateur=navigateur,
            dossier_secours=dossier, port=0, url_locale="http://127.0.0.1:0/",
        )
        return poste

    def test_cycle_complet_surveillance_navigateur_et_etat(self):
        navigateur = FauxNavigateur()
        with tempfile.TemporaryDirectory() as tmp:
            poste = self._poste([False, False, True, False, False], navigateur, dossier=tmp)
            poste.preparer()
            self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                             "lancer")
            self.assertEqual(navigateur.lancements, 1)
            self.assertFalse(poste.etat.en_ligne)
            self.assertTrue((Path(tmp) / "fabboard.html").is_file())
            self.assertTrue((Path(tmp) / "secours.json").is_file())

            # Toujours hors ligne, navigateur vivant : rien de plus.
            self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                             "aucune")
            self.assertEqual(navigateur.lancements, 1)
            self.assertEqual(navigateur.arrets, 0)

            # Retour du serveur : la page de secours revient d'elle-meme.
            self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                             "aucune")
            self.assertTrue(poste.etat.en_ligne)
            self.assertEqual(poste.surveillance.essais, 3)
            self.assertEqual(navigateur.lancements, 1)

            # Le serveur retombe : le navigateur est relance sur la page de secours.
            self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                             "relancer")
            self.assertEqual(navigateur.arrets, 1)
            self.assertEqual(navigateur.lancements, 2)
            self.assertFalse(poste.etat.en_ligne)

            # Le navigateur meurt : il est relance, toujours sans touche a presser.
            navigateur.actif_maintenant = False
            self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                             "lancer")
            self.assertEqual(navigateur.lancements, 3)

    def test_sans_navigateur_le_serveur_local_suffit(self):
        poste = self._poste([False], None)
        self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                         "aucune")
        self.assertFalse(poste.etat.en_ligne)
        self.assertEqual(poste.etat.instantane()["essais"], 1)

    def test_navigateur_en_erreur_ne_coupe_pas_la_surveillance(self):
        class NavigateurEnPanne(FauxNavigateur):
            def lancer(self):
                raise RuntimeError("Navigateur introuvable")

        navigateur = NavigateurEnPanne()
        poste = self._poste([False, True], navigateur)
        # Le navigateur ne demarre pas : l'erreur est journalisee, le serveur
        # local continue d'etre servi et l'etat passe bien en ligne au retour.
        self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                         "lancer")
        self.assertEqual(poste.traiter_evenement(poste.surveillance.sonder_maintenant()),
                         "lancer")
        self.assertTrue(poste.etat.en_ligne)
        self.assertEqual(navigateur.lancements, 0)


class BatsTest(unittest.TestCase):
    CAS = [
        ("PretGo/comptoir_kiosque.bat", "pretgo", "5099", "http://servlefchr:5000/"),
        ("FabBoard/ecran_kiosque.bat", "fabboard", "5589", "http://servlefchr:5580/"),
    ]

    def test_bats_fin_de_ligne_crlf_et_contenu(self):
        for relatif, app, port, url in self.CAS:
            with self.subTest(fichier=relatif):
                donnees = (ROOT / relatif).read_bytes()
                self.assertNotIn(b"\n", donnees.replace(b"\r\n", b""), "CRLF attendu")
                texte = donnees.decode("ascii")
                self.assertTrue(texte.startswith("@echo off\r\n"))
                self.assertIn("chcp 65001", texte)
                self.assertIn(f'set "APP={app}"', texte)
                self.assertIn(f'set "URL_SERVEUR={url}"', texte)
                self.assertIn(f'set "PORT_SECOURS={port}"', texte)
                self.assertIn('scripts\\poste_secours.py', texte)
                self.assertIn('--app %APP% --url "%URL_SERVEUR%"', texte)
                self.assertIn("--kiosque", texte)
                self.assertIn(":boucle", texte)
                self.assertIn("goto boucle", texte)
                self.assertIn("timeout /t 3 /nobreak", texte)
                self.assertNotIn("pause", texte.lower())
                minuscule = texte.lower()
                for mot in ("password", "token", "secret", "mot de passe"):
                    self.assertNotIn(mot, minuscule)

    def test_chaque_bat_a_son_port_local(self):
        ports = [cas[2] for cas in self.CAS]
        self.assertEqual(len(ports), len(set(ports)))


if __name__ == "__main__":
    unittest.main()
