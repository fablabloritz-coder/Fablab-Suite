"""Harmonisation des modes : un seul calcul pour toutes les combinaisons.

Le test parcourt les 2 versions x 4 expositions x 2 connexions (16 cas) et
verifie, sans cas ecrit a la main, l'hote des applications, l'emetteur
Keycloak attendu, l'URL de retour OIDC et les valeurs ecrites dans
l'environnement de la version active.
"""

import itertools
import sys
import tempfile
import types
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_keycloak as keycloak  # noqa: E402
import fabsuite_modes as modes  # noqa: E402
import fabsuite_ssh_gui  # noqa: E402
from fabsuite_health import parse_env  # noqa: E402

HOTE = "192.168.1.65"
DOMAINE = "lycee.example"
ISSUER_PUBLIC = "https://keycloak.mawheart.fr/realms/fabsuite"
CHEMIN = "/oidc/callback"


def _env(exposition, connexion, version):
    env = {
        modes.EXPOSITION_KEY: exposition,
        modes.ENV_OIDC_ENABLED: "1" if connexion == "sso" else "0",
        modes.ENV_DOMAINE: DOMAINE if exposition == "domaine" else "",
        "FABSUITE_CHANNEL": version,
    }
    if exposition in ("local", "https-local"):
        env[modes.ENV_LOCAL_IP] = HOTE
    else:
        env[modes.ENV_LOCAL_IP] = ""
    if exposition == "https-local":
        env[modes.ENV_TLS_HOST] = HOTE
    return env


def _port(app_id, version, tls=False):
    app = next(a for a in modes.APPS if a["id"] == app_id)
    if tls:
        return app["tls_port"]
    decalage = modes.PORT_OFFSET_BETA if version == "beta" else 0
    return app["port"] + decalage


class CombinaisonsTest(unittest.TestCase):
    def test_les_16_combinaisons_sont_definies_et_coherentes(self):
        cas_valides = 0
        for version, exposition, connexion in itertools.product(
            modes.VERSIONS, modes.EXPOSITIONS, modes.CONNEXIONS
        ):
            with self.subTest(
                version=version, exposition=exposition, connexion=connexion
            ):
                env = _env(exposition, connexion, version)
                refuse_beta_https = version == "beta" and exposition == "https-local"
                issuer_choisi = ""
                if connexion == "sso":
                    issuer_choisi = (
                        f"https://keycloak.{DOMAINE}/realms/fabsuite"
                        if exposition == "domaine"
                        else ISSUER_PUBLIC
                    )
                modele = modes.resoudre(
                    env,
                    version=version,
                    exposition=exposition,
                    connexion=connexion,
                    issuer=issuer_choisi,
                    hote_local=HOTE,
                )
                problemes = modes.controler(modele)
                bloquants = [p for p in problemes if p.get("bloquant")]
                if refuse_beta_https:
                    self.assertEqual(len(bloquants), 1)
                    self.assertEqual(
                        bloquants[0]["code"], "https_local_beta_interdit"
                    )
                    self.assertIn("stable", bloquants[0]["message"])
                    continue
                self.assertEqual(bloquants, [], modele)
                cas_valides += 1

                # Hote public des applications, derive par exposition et version.
                for app in modes.APPS:
                    app_id = app["id"]
                    if exposition == "local-only":
                        attendu = f"http://127.0.0.1:{_port(app_id, version)}"
                    elif exposition == "local":
                        attendu = f"http://{HOTE}:{_port(app_id, version)}"
                    elif exposition == "https-local":
                        attendu = f"https://{HOTE}:{_port(app_id, version, tls=True)}"
                    else:
                        attendu = (
                            f"https://{app['sous_domaine']}.{DOMAINE}"
                        )
                    self.assertEqual(modele["urls_apps"][app_id], attendu)

                    # Meme calcul pour l'URL de retour OIDC.
                    retour = modele["urls_retour_oidc"][app_id]
                    self.assertEqual(retour, attendu + CHEMIN)
                    self.assertEqual(
                        urlsplit(retour).hostname, urlsplit(attendu).hostname
                    )
                    self.assertEqual(urlsplit(retour).port, urlsplit(attendu).port)
                    self.assertEqual(urlsplit(retour).scheme, urlsplit(attendu).scheme)

                    if exposition == "domaine":
                        # Aucun port local sur un domaine public.
                        self.assertIsNone(urlsplit(attendu).port)
                        self.assertTrue(attendu.startswith("https://"))
                    if exposition in ("local", "https-local"):
                        # Aucun melange avec le domaine public.
                        self.assertNotIn(DOMAINE, attendu)
                        self.assertNotIn(DOMAINE, retour)

                # Emetteur Keycloak attendu.
                if connexion == "local":
                    self.assertEqual(modele["emetteur_keycloak"], "")
                    self.assertEqual(modele["valeurs_oidc"], {})
                elif exposition == "domaine":
                    self.assertEqual(
                        modele["emetteur_keycloak"],
                        f"https://keycloak.{DOMAINE}/realms/fabsuite",
                    )
                else:
                    # Un emetteur public configure reste public, jamais reecrit
                    # en hote local, quel que soit le mode d'exposition.
                    self.assertEqual(modele["emetteur_keycloak"], ISSUER_PUBLIC)

                # Valeurs ecrites dans l'environnement de la version active.
                valeurs = modele["valeurs_env"]
                self.assertEqual(valeurs[modes.EXPOSITION_KEY], exposition)
                self.assertEqual(
                    valeurs[modes.ENV_OIDC_ENABLED],
                    "1" if connexion == "sso" else "0",
                )
                self.assertEqual(
                    valeurs[modes.ENV_DOMAINE],
                    DOMAINE if exposition == "domaine" else "",
                )
                self.assertEqual(
                    valeurs[modes.ENV_BIND_IP],
                    "127.0.0.1" if exposition == "local-only" else "0.0.0.0",
                )
                self.assertEqual(
                    valeurs[modes.ENV_LOCAL_IP],
                    HOTE if exposition in ("local", "https-local") else "",
                )
                if exposition == "https-local":
                    self.assertEqual(valeurs[modes.ENV_TLS_HOST], HOTE)
                else:
                    self.assertNotIn(modes.ENV_TLS_HOST, valeurs)
                if connexion == "sso":
                    self.assertEqual(
                        valeurs[modes.ENV_OIDC_ISSUER],
                        modele["emetteur_keycloak"],
                    )
                else:
                    self.assertNotIn(modes.ENV_OIDC_ISSUER, valeurs)

                # Valeurs du GUI (ecriture du .env actif) coherentes avec le modele.
                gui = modes.valeurs_env_gui(modele)
                self.assertEqual(gui[modes.EXPOSITION_KEY], exposition)
                self.assertEqual(gui[modes.ENV_DOMAINE], valeurs[modes.ENV_DOMAINE])
                self.assertEqual(gui[modes.ENV_LOCAL_IP], valeurs[modes.ENV_LOCAL_IP])
                self.assertEqual(
                    gui[modes.ENV_OIDC_ENABLED], valeurs[modes.ENV_OIDC_ENABLED]
                )
                if exposition == "https-local":
                    self.assertEqual(gui[modes.ENV_TLS_HOST], HOTE)
                self.assertNotIn("keycloak", gui.get(modes.ENV_LOCAL_IP, "").lower())

                # Valeurs OIDC ecrites par Keycloak pour les applications.
                oidc = modele["valeurs_oidc"]
                if connexion == "sso":
                    self.assertEqual(oidc[modes.ENV_OIDC_ISSUER], modele["emetteur_keycloak"])
                    self.assertEqual(oidc[modes.ENV_LOCAL_IP], valeurs[modes.ENV_LOCAL_IP])
                    for app in modes.APPS:
                        cle = f"{app['env_prefix']}_OIDC_REDIRECT_URL"
                        self.assertEqual(oidc[cle], modele["urls_retour_oidc"][app["id"]])
                else:
                    self.assertEqual(oidc, {})

                # Ports par version : +100 en beta.
                for app in modes.APPS:
                    self.assertEqual(
                        modele["ports"][app["id"]], _port(app["id"], version)
                    )

        self.assertEqual(cas_valides, 14)

    def test_ecriture_env_reelle_et_urls_keycloak_pour_les_16_cas(self):
        for version, exposition, connexion in itertools.product(
            modes.VERSIONS, modes.EXPOSITIONS, modes.CONNEXIONS
        ):
            if version == "beta" and exposition == "https-local":
                continue
            with self.subTest(
                version=version, exposition=exposition, connexion=connexion
            ):
                env = _env(exposition, connexion, version)
                issuer = ""
                if connexion == "sso":
                    issuer = (
                        f"https://keycloak.{DOMAINE}/realms/fabsuite"
                        if exposition == "domaine"
                        else ISSUER_PUBLIC
                    )
                modele = modes.resoudre(
                    env,
                    version=version,
                    exposition=exposition,
                    connexion=connexion,
                    issuer=issuer,
                    hote_local=HOTE,
                )
                self.assertEqual(modes.controler(modele), [])
                with tempfile.TemporaryDirectory() as dossier:
                    chemin = Path(dossier) / ".env"
                    chemin.write_text(
                        "\n".join(f"{c}={v}" for c, v in env.items()) + "\n",
                        encoding="utf-8",
                    )
                    backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
                    backend.state = {"run_mode": "ssh", "host": HOTE}
                    backend._is_local_mode = lambda: False
                    backend._require_connection = lambda: None
                    backend._resolve_remote_dir = lambda: dossier
                    backend._health_env_path = lambda _d: dossier + "/.env"
                    backend._simple_canal_demande = lambda _c: ""
                    backend._read_remote_text = lambda _chemin: chemin.read_text(
                        encoding="utf-8"
                    )
                    backend._write_remote_env = lambda _chemin, texte: chemin.write_text(
                        texte, encoding="utf-8"
                    )
                    backend._log = lambda _message: None
                    resultat = backend.health_save_env(
                        modes.valeurs_env_gui(modele)
                    )
                    self.assertTrue(resultat.get("ok"), resultat)
                    ecrit = parse_env(chemin.read_text(encoding="utf-8"))
                    self.assertEqual(ecrit[modes.EXPOSITION_KEY], exposition)
                    self.assertEqual(
                        ecrit[modes.ENV_DOMAINE],
                        DOMAINE if exposition == "domaine" else "",
                    )
                    self.assertEqual(
                        ecrit[modes.ENV_OIDC_ENABLED],
                        "1" if connexion == "sso" else "0",
                    )
                    self.assertEqual(
                        ecrit[modes.ENV_LOCAL_IP],
                        HOTE if exposition in ("local", "https-local") else "",
                    )
                    self.assertEqual(
                        ecrit["FABSUITE_BIND_IP"],
                        "127.0.0.1" if exposition == "local-only" else "0.0.0.0",
                    )
                    if exposition == "https-local":
                        self.assertEqual(ecrit[modes.ENV_TLS_HOST], HOTE)
                if connexion == "sso":
                    urls = keycloak.urls_retour(env)
                    for app in modes.APPS:
                        self.assertIn(
                            modele["urls_retour_oidc"][app["id"]],
                            urls[app["id"]],
                        )

    def test_emetteur_local_par_defaut_sans_emetteur_configure(self):
        for exposition, attendu in (
            ("local-only", "http://127.0.0.1:8080/realms/fabsuite"),
            ("local", f"http://{HOTE}:8080/realms/fabsuite"),
            ("https-local", f"http://{HOTE}:8080/realms/fabsuite"),
        ):
            with self.subTest(exposition=exposition):
                modele = modes.resoudre(
                    _env(exposition, "sso", "stable"),
                    exposition=exposition,
                    connexion="sso",
                    hote_local=HOTE,
                )
                self.assertEqual(modele["emetteur_keycloak"], attendu)
                self.assertEqual(modes.controler(modele), [])

    def test_http_reseau_garde_emetteur_public_et_url_locale(self):
        # Defaut corrige par la PR #474 : jamais keycloak.mawheart.fr:<port>.
        env = _env("local", "sso", "stable")
        modele = modes.resoudre(
            env,
            version="stable",
            exposition="local",
            connexion="sso",
            issuer=ISSUER_PUBLIC,
            hote_local=HOTE,
        )
        self.assertEqual(modele["emetteur_keycloak"], ISSUER_PUBLIC)
        self.assertEqual(
            modele["urls_retour_oidc"]["fabhome"],
            f"http://{HOTE}:3001/oidc/callback",
        )
        self.assertEqual(modele["local_ip"], HOTE)
        self.assertNotIn("keycloak.mawheart.fr", modele["urls_retour_oidc"]["fabhome"])


class CoherenceEtRefusTest(unittest.TestCase):
    def test_domaine_public_jamais_avec_port_local(self):
        env = {
            modes.EXPOSITION_KEY: "domaine",
            modes.ENV_DOMAINE: DOMAINE,
        }
        modele = modes.resoudre(env, version="stable", connexion="sso",
                                 issuer=ISSUER_PUBLIC)
        self.assertEqual(modes.controler(modele)[0]["code"],
                         "melange_domaine_emetteur_local")
        # Meme avec un emetteur coherent, aucune URL ne porte de port local.
        modele = modes.resoudre(
            env,
            version="stable",
            connexion="sso",
            issuer=f"https://keycloak.{DOMAINE}/realms/fabsuite",
        )
        self.assertEqual(modes.controler(modele), [])
        for url in modele["urls_apps"].values():
            self.assertIsNone(urlsplit(url).port)
            self.assertTrue(url.startswith("https://"))

    def test_ip_publique_refusee_comme_domaine(self):
        modele = modes.resoudre(
            {
                modes.EXPOSITION_KEY: "domaine",
                modes.ENV_DOMAINE: HOTE,
            },
            version="stable",
            connexion="local",
        )
        codes = [p["code"] for p in modes.controler(modele)]
        self.assertIn("domaine_invalide", codes)

    def test_local_ip_pollue_par_domaine_public_est_ignore(self):
        env = {
            modes.EXPOSITION_KEY: "local",
            modes.ENV_LOCAL_IP: "keycloak.mawheart.fr",
        }
        modele = modes.resoudre(
            env,
            version="stable",
            exposition="local",
            connexion="sso",
            issuer=ISSUER_PUBLIC,
            hote_local="",
            ip_locale=HOTE,
        )
        self.assertEqual(modele["hote_local"], HOTE)
        self.assertEqual(modele["local_ip"], HOTE)
        self.assertEqual(modele["urls_retour_oidc"]["fabhome"],
                         f"http://{HOTE}:3001/oidc/callback")
        self.assertEqual(modele["emetteur_keycloak"], ISSUER_PUBLIC)

    def test_tls_host_public_jamais_ajoute_en_port_local(self):
        env = {
            modes.EXPOSITION_KEY: "domaine",
            modes.ENV_DOMAINE: DOMAINE,
            modes.ENV_TLS_HOST: f"suite.{DOMAINE}",
        }
        urls = modes.urls_retour_oidc_autorisees(env, version="stable")
        for app_id, liste in urls.items():
            with self.subTest(app=app_id):
                self.assertIn(
                    f"https://{app_id}.{DOMAINE}/oidc/callback", liste
                )
                for uri in liste:
                    self.assertFalse(uri.startswith(f"http://suite.{DOMAINE}:"))

    def test_adresse_locale_introuvable_refusee(self):
        modele = modes.resoudre(
            {modes.EXPOSITION_KEY: "local", modes.ENV_OIDC_ENABLED: "0"},
            version="stable",
            exposition="local",
            connexion="local",
            hote_local="",
            ip_locale="",
        )
        codes = [p["code"] for p in modes.controler(modele)]
        self.assertIn("hote_local_introuvable", codes)
        self.assertTrue(any(p.get("bloquant") for p in modes.controler(modele)))

    def test_tls_host_public_refuse_en_https_local_et_ignore_en_local(self):
        env = {
            modes.EXPOSITION_KEY: "https-local",
            modes.ENV_TLS_HOST: f"suite.{DOMAINE}",
            modes.ENV_LOCAL_IP: HOTE,
        }
        modele = modes.resoudre(
            env, version="stable", exposition="https-local", connexion="local",
            hote_local=HOTE,
        )
        codes = [p["code"] for p in modes.controler(modele)]
        self.assertIn("tls_hote_public", codes)
        env_local = {
            modes.EXPOSITION_KEY: "local",
            modes.ENV_TLS_HOST: f"suite.{DOMAINE}",
            modes.ENV_LOCAL_IP: HOTE,
        }
        modele_local = modes.resoudre(
            env_local, version="stable", exposition="local", connexion="local",
            hote_local=HOTE,
        )
        self.assertEqual(modes.controler(modele_local), [])
        self.assertNotIn(DOMAINE, modele_local["urls_apps"]["fabhome"])

    def test_emetteur_public_avec_port_local_refuse(self):
        modele = modes.resoudre(
            _env("local", "sso", "stable"),
            version="stable",
            exposition="local",
            connexion="sso",
            issuer="http://keycloak.mawheart.fr:3001/realms/fabsuite",
            hote_local=HOTE,
        )
        codes = [p["code"] for p in modes.controler(modele)]
        self.assertIn("emetteur_public_invalide", codes)

    def test_gui_garde_domaine_enregistre_quand_champ_vide(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh", "host": HOTE}
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend._registration_host_for_server = lambda: HOTE
        backend.beta_status = lambda: {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": False,
            "beta_containers": 0,
        }
        backend._simple_target_channel = lambda canal, etat: "stable"
        backend._simple_read_env = lambda actif, etat: {
            modes.EXPOSITION_KEY: "domaine",
            modes.ENV_DOMAINE: DOMAINE,
            modes.ENV_OIDC_ENABLED: "0",
        }
        backend._run_async = lambda *args, **kwargs: None
        resultat = backend.simple_install_update("domaine", "local", "stable", "")
        self.assertTrue(resultat.get("ok"), resultat)

    def test_sso_sans_keycloak_joignable_refuse(self):
        modele = modes.resoudre(
            _env("local", "sso", "stable"),
            version="stable",
            exposition="local",
            connexion="sso",
            issuer=ISSUER_PUBLIC,
            hote_local=HOTE,
        )
        self.assertEqual(modes.controler(modele), [])
        controles = modes.controler(
            modele,
            keycloak_joignable=False,
            keycloak_message="Docker indisponible",
        )
        self.assertEqual(controles[-1]["code"], "keycloak_injoignable")
        self.assertIn("Compte admin local", controles[-1]["message"])

    def test_beta_ports_derive_unique(self):
        import fabsuite_beta

        self.assertEqual(fabsuite_beta.PORT_OFFSET, modes.PORT_OFFSET_BETA)
        ports = fabsuite_beta.beta_ports("FABHOME_PORT=3001\n")
        self.assertEqual(ports["FABHOME_PORT"], 3101)
        self.assertEqual(ports["FABTRACK_PORT"], 5655)
        self.assertEqual(ports["PRETGO_PORT"], 5100)
        self.assertEqual(ports["FABBOARD_PORT"], 5680)
        self.assertEqual(ports["FABINVENTORY_PORT"], 5690)

    def test_gui_refuse_adresse_locale_introuvable(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh", "host": ""}
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend._registration_host_for_server = lambda: ""
        backend.beta_status = lambda: {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": False,
            "beta_containers": 0,
        }
        backend._simple_target_channel = lambda canal, etat: "stable"
        backend._simple_read_env = lambda actif, etat: {}
        resultat = backend.simple_install_update("local", "local")
        self.assertFalse(resultat["ok"])
        self.assertIn("Adresse locale", resultat["titre"])

    def test_gui_refuse_sso_si_keycloak_injoignable(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh", "host": HOTE}
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend._registration_host_for_server = lambda: HOTE
        backend.beta_status = lambda: {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": False,
            "beta_containers": 0,
        }
        backend._simple_target_channel = lambda canal, etat: "stable"
        backend._simple_read_env = lambda actif, etat: {}
        backend.keycloak_state = lambda: {
            "ok": True,
            "etat": "erreur",
            "message": "Docker indisponible : le daemon ne repond pas.",
        }
        resultat = backend.simple_install_update("local", "sso")
        self.assertFalse(resultat["ok"])
        self.assertIn("connexion", resultat["titre"].lower())
        self.assertIn("Compte admin local", resultat["action"])

    def test_gui_refuse_https_local_beta(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"run_mode": "ssh", "host": HOTE}
        backend._is_local_mode = lambda: False
        backend._require_connection = lambda: None
        backend.beta_status = lambda: {
            "active_channel": "stable",
            "stable_installed": True,
            "beta_installed": True,
            "beta_containers": 0,
        }
        backend._simple_target_channel = lambda canal, etat: "beta"
        backend._simple_read_env = lambda actif, etat: {}
        resultat = backend.simple_install_update(
            "https-local", "local", "beta"
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("stable", resultat["message"])

    def test_simple_addresses_lit_le_meme_calcul(self):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"host": HOTE, "run_mode": "ssh"}
        for exposition in modes.EXPOSITIONS:
            with self.subTest(exposition=exposition):
                env = _env(exposition, "local", "stable")
                lignes = backend.simple_addresses(env, exposition)
                modele = modes.resoudre(
                    env,
                    version="stable",
                    exposition=exposition,
                    hote_local=HOTE,
                )
                self.assertEqual(
                    [ligne["url"] for ligne in lignes],
                    [modele["urls_apps"][app["id"]] for app in modes.APPS],
                )


if __name__ == "__main__":
    unittest.main()
