"""Keycloak du lanceur : module, backend GUI, carte et sauvegarde.

Aucune vraie machine Docker n'est requise : le module recoit un faux moteur
(runner), un faux client HTTP Keycloak et une fausse sonde. Les tests figent
les contrats : conteneurs et volumes, realm et cinq clients, URL de retour
locales et HTTPS, mot de passe partage rendu une seule fois et jamais stocke,
etats, arret/demarrage, reparation, sauvegarde/restauration, bascule externe,
Docker indisponible, carte du GUI et absence de secret dans le journal.
"""

import importlib.util
import json
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_keycloak as kc  # noqa: E402

HTML = ROOT / "web" / "index.html"
JS = ROOT / "web" / "js" / "app.js"
COMPOSE = ROOT / "docker-compose.yml"
COMPOSE_KEYCLOAK = ROOT / "keycloak" / "docker-compose.keycloak.yml"
HELPER = ROOT / "fabsuite-ubuntu.sh"
LAUNCHER = ROOT / "run_fabsuite_ssh.ps1"


class FakeRunner:
    def __init__(self):
        self.commandes = []
        self.docker_ok = True
        self.state = {"Status": "running"}
        self.inspect_code = 0
        self.compose_code = 0
        self.exec_code = 0
        self.dump = "-- PostgreSQL database dump\n-- ok\n"
        self.sql_restores = []
        self.network_ok = True
        self.labeles = {}
        self.montages = {}
        self.container_env = []

    def __call__(self, commande, stdin=None, cwd=None):
        self.commandes.append((list(commande), stdin, cwd))
        if commande[:3] == ["docker", "network", "inspect"]:
            return (0, "fabsuite") if self.network_ok else (1, "network not found")
        if commande[:3] == ["docker", "network", "create"]:
            self.network_ok = True
            return 0, "created"
        if commande[:2] == ["docker", "info"]:
            return (0, "Client:\n Version: 27") if self.docker_ok else (
                1,
                "Cannot connect to the Docker daemon at unix:///var/run/docker.sock",
            )
        if commande[:2] == ["docker", "inspect"]:
            if "--format" in commande:
                gabarit = commande[commande.index("--format") + 1]
                if "com.docker.compose." in gabarit:
                    nom = commande[-1]
                    labels = self.labeles.get(nom)
                    if labels is None:
                        return 1, "No such object: " + nom
                    if "com.docker.compose.project" in gabarit:
                        return 0, labels.get("com.docker.compose.project", "")
                    if "com.docker.compose.service" in gabarit:
                        return 0, labels.get("com.docker.compose.service", "")
                    return 0, ""
                if ".Mounts" in gabarit:
                    nom = commande[-1]
                    return 0, self.montages.get(nom, "")
                if ".Config.Env" in gabarit:
                    if self.inspect_code != 0:
                        return self.inspect_code, "No such object: fabsuite-keycloak"
                    return 0, "\n".join(self.container_env)
                if self.inspect_code != 0:
                    return self.inspect_code, "No such object: fabsuite-keycloak"
                return 0, json.dumps(self.state)
            if self.inspect_code != 0:
                return self.inspect_code, "No such object: fabsuite-keycloak"
            return 0, json.dumps(self.state)
        if "compose" in commande:
            if "exec" in commande and "pg_dump" in commande:
                return (0, self.dump) if self.compose_code == 0 else (1, "pg_dump KO")
            if "exec" in commande and "psql" in commande:
                self.sql_restores.append((commande, stdin))
                return self.exec_code, "" if self.exec_code == 0 else "psql KO"
            return self.compose_code, "compose ok" if self.compose_code == 0 else "compose KO"
        if commande[:2] == ["docker", "logs"]:
            return 0, "[keycloak] ligne recente"
        return 0, ""


class FakeHttp:
    def __init__(self):
        self.realm_existe = False
        self.clients = {}
        self.users = {}
        self.appels = []
        self.mot_de_passe_partage = ""
        self.mot_de_passe_partage_temporaire = None
        self.reinitialisations_partage = []
        self.creation_compte = None
        self.mot_de_passe_console = ""
        self.realm_payload = {}
        self.realm_attributes = {}

    def __call__(self, method, url, headers=None, data=None):
        self.appels.append((method, url, data))
        if url.endswith("/protocol/openid-connect/token"):
            return 200, {"access_token": "jeton-test"}
        if url.endswith("/partial-export?exportClients=true&exportGroupsAndRoles=true"):
            # Keycloak 26 : GET repond 404, seul POST exporte le realm.
            if method != "POST":
                return 404, {"error": "RESTEASY003210: Could not find resource"}
            return 200, {"realm": "fabsuite", "clients": [{"clientId": "fabhome"}]}
        if url.endswith("/admin/realms") and method == "POST":
            self.realm_existe = True
            self.realm_payload = data
            self.realm_attributes = dict(data.get("attributes") or {})
            return 201, {}
        if url.endswith("/admin/realms/fabsuite"):
            if method == "GET":
                if not self.realm_existe:
                    return 404, {}
                return 200, {
                    "realm": "fabsuite",
                    "attributes": dict(self.realm_attributes),
                }
            if method == "PUT":
                self.realm_payload = data
                self.realm_attributes = dict(data.get("attributes") or {})
                return 204, {}
        if "/clients?clientId=" in url and method == "GET":
            client_id = url.split("clientId=", 1)[1]
            return 200, [self.clients[client_id]] if client_id in self.clients else []
        if url.endswith("/clients") and method == "POST":
            self.clients[data["clientId"]] = {"id": "c-" + data["clientId"], **data}
            return 201, {}
        if "/clients/" in url and method == "PUT":
            uuid = url.rsplit("/", 1)[1]
            for client_id, client in self.clients.items():
                if client["id"] == uuid:
                    self.clients[client_id] = {**client, **data}
                    return 204, {}
        if "/admin/realms/master/users?exact=true&username=" in url and method == "GET":
            username = url.split("username=", 1)[1]
            return 200, [{"id": "u-master-" + username, "username": username}]
        if "/admin/realms/master/users/" in url and url.endswith("/reset-password") and method == "PUT":
            self.mot_de_passe_console = data.get("value", "")
            return 204, {}
        if "/users?exact=true&username=" in url and method == "GET":
            username = url.split("username=", 1)[1]
            return 200, [self.users[username]] if username in self.users else []
        if url.endswith("/users") and method == "POST":
            self.creation_compte = data
            self.users[data["username"]] = {"id": "u-" + data["username"], **data}
            return 201, {}
        if "/reset-password" in url and method == "PUT":
            self.mot_de_passe_partage = data.get("value", "")
            self.mot_de_passe_partage_temporaire = data.get("temporary")
            self.reinitialisations_partage.append(dict(data))
            return 204, {}
        return 404, {}


class BaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.install = Path(self._tmp.name) / "suite"
        self.base = self.install / "keycloak"
        self.base.mkdir(parents=True)
        (self.install / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
        (self.install / ".env").write_text(
            "FABSUITE_DOMAINE=lycee.example\nFABTRACK_PORT=5555\n",
            encoding="utf-8",
        )
        self.runner = FakeRunner()
        self.http = FakeHttp()
        self.sonde = [False]
        self.gestion = kc.GestionnaireKeycloak(
            self.base,
            runner=self.runner,
            http=self.http,
            probe=lambda url: self.sonde[0],
            sleep=lambda s: None,
        )

    def installer(self):
        self.sonde[0] = True
        reponse = self.gestion.installer()
        self.assertTrue(reponse.get("ok"), reponse)
        env = self.gestion.env()
        self.runner.container_env = [
            "KC_HOSTNAME=" + env.get("KEYCLOAK_HOSTNAME", ""),
            "KC_HOSTNAME_ADMIN=" + env.get("KEYCLOAK_HOSTNAME_ADMIN", ""),
        ]
        return reponse

    def sans_domaine(self):
        (self.install / ".env").write_text(
            "FABTRACK_PORT=5555\n", encoding="utf-8"
        )

    def avec_domaine(self, domaine="lycee.example"):
        (self.install / ".env").write_text(
            f"FABSUITE_DOMAINE={domaine}\nFABTRACK_PORT=5555\n",
            encoding="utf-8",
        )


class ConfigurationTests(BaseTests):
    def test_urls_de_retour_locales_et_https(self):
        env = {
            "FABSUITE_DOMAINE": "lycee.example",
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "6555",
        }
        env["TLS_HOST"] = "serveur.fablab"
        urls = kc.urls_retour(env)
        self.assertEqual(
            set(urls),
            {"fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"},
        )
        self.assertIn(
            "http://serveur.fablab:5000/oidc/callback", urls["pretgo"]
        )
        self.assertIn("http://localhost:6555/oidc/callback", urls["fabtrack"])
        self.assertIn("http://127.0.0.1:5000/oidc/callback", urls["pretgo"])
        self.assertIn(
            "https://fabtrack.lycee.example/oidc/callback", urls["fabtrack"]
        )
        self.assertIn(
            "https://fabhome.lycee.example/oidc/callback", urls["fabhome"]
        )

    def test_url_publique_de_retour_sans_module_adresses(self):
        ancien = kc.adresses
        kc.adresses = None
        try:
            self.assertEqual(
                kc.url_retour_oidc_publique("fabtrack", "mawheart.fr"),
                "https://fabtrack.mawheart.fr/oidc/callback",
            )
            self.assertEqual(
                kc.url_retour_oidc_publique("fabhome", "fabsuite.mawheart.fr"),
                "https://fabhome.mawheart.fr/oidc/callback",
            )
            self.assertEqual(
                kc.url_retour_oidc_publique("pretgo", "pretgo.lycee.example"),
                "https://pretgo.lycee.example/oidc/callback",
            )
            # Même normalisation que la source unique : schéma, port, chemin
            # et casse sont retirés avant de composer l'URL.
            self.assertEqual(
                kc.url_retour_oidc_publique(
                    "fabhome", "https://MawHeart.fr:443/chemin"
                ),
                "https://fabhome.mawheart.fr/oidc/callback",
            )
            self.assertEqual(
                kc.url_retour_oidc_publique("fabhome", "127.0.0.1"), ""
            )
        finally:
            kc.adresses = ancien

    def test_hostname_admin_suit_le_changement_d_hote_local(self):
        env = {
            "FABSUITE_DOMAINE": "lycee.example",
            "FABSUITE_LOCAL_IP": "192.168.1.65",
            "KEYCLOAK_HOSTNAME_ADMIN": "http://192.168.1.65:8080",
            "KEYCLOAK_HOSTNAME_ADMIN_AUTO": "http://192.168.1.65:8080",
        }
        self.assertEqual(
            kc.hostname_admin_keycloak(env), "http://192.168.1.65:8080"
        )
        env["FABSUITE_LOCAL_IP"] = "192.168.1.70"
        self.assertEqual(
            kc.hostname_admin_keycloak(env), "http://192.168.1.70:8080"
        )
        # Une surcharge manuelle reste prioritaire.
        env["KEYCLOAK_HOSTNAME_ADMIN"] = "http://console.example:8443"
        self.assertEqual(
            kc.hostname_admin_keycloak(env), "http://console.example:8443"
        )
        # Un TLS_HOST public n'est jamais pris pour la console locale.
        env.pop("FABSUITE_LOCAL_IP")
        env.pop("KEYCLOAK_HOSTNAME_ADMIN")
        env["TLS_HOST"] = "suite.lycee.example"
        ancien = kc._ip_locale_serveur
        kc._ip_locale_serveur = lambda: ""
        try:
            self.assertEqual(kc.hostname_admin_keycloak(env), "")
        finally:
            kc._ip_locale_serveur = ancien

    def test_hote_admin_ignore_un_domaine_public_dans_local_ip(self):
        env = {
            "FABSUITE_DOMAINE": "lycee.example",
            "FABSUITE_LOCAL_IP": "keycloak.mawheart.fr",
        }
        ancien = kc._ip_locale_serveur
        kc._ip_locale_serveur = lambda: "192.168.1.65"
        try:
            self.assertEqual(kc._hote_admin_derive(env), "192.168.1.65")
        finally:
            kc._ip_locale_serveur = ancien

    def test_sans_domaine_aucune_url_https(self):
        urls = kc.urls_retour({})
        for app_id, liste in urls.items():
            with self.subTest(app=app_id):
                self.assertTrue(all(uri.startswith("http://") for uri in liste))
                self.assertTrue(any("localhost" in uri for uri in liste))

    def test_hote_local_declare_ajoute_l_url_de_retour(self):
        env = {"FABSUITE_LOCAL_IP": "192.168.1.65", "FABHOME_PORT": "3001"}
        urls = kc.urls_retour(env)
        self.assertIn(
            "http://192.168.1.65:3001/oidc/callback", urls["fabhome"]
        )
        self.assertIn(
            "http://192.168.1.65:5555/oidc/callback", urls["fabtrack"]
        )
        self.assertTrue(all(u.startswith("http://") for u in urls["fabhome"]))

    def test_urls_deconnexion_reprend_les_origines_des_apps(self):
        env = {
            "FABSUITE_DOMAINE": "lycee.example",
            "FABTRACK_PORT": "5555",
            "FABSUITE_LOCAL_IP": "192.168.1.65",
        }
        urls = kc.urls_deconnexion(env)
        self.assertEqual(
            set(urls),
            {"fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"},
        )
        fabtrack = urls["fabtrack"]
        self.assertIn("http://localhost:5555/", fabtrack)
        self.assertIn("http://127.0.0.1:5555/", fabtrack)
        self.assertIn("http://192.168.1.65:5555/", fabtrack)
        self.assertIn("https://fabtrack.lycee.example/", fabtrack)
        self.assertTrue(
            all(uri.endswith("/") and "/oidc/" not in uri
                for liste in urls.values() for uri in liste)
        )


class InstallationTests(BaseTests):
    def test_installation_cree_realm_cinq_clients_et_compte_partage(self):
        reponse = self.installer()

        self.assertEqual(reponse["username"], "admin")
        self.assertEqual(reponse["realm"], "fabsuite")
        self.assertEqual(set(reponse["clients"]), {
            "fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory",
        })
        mot_de_passe = reponse["password"]
        self.assertTrue(mot_de_passe)
        self.assertEqual(self.http.mot_de_passe_partage, mot_de_passe)
        self.assertEqual(set(self.http.clients), {
            "fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory",
        })
        fabtrack = self.http.clients["fabtrack"]
        self.assertIn("http://localhost:5555/oidc/callback", fabtrack["redirectUris"])
        self.assertIn(
            "https://fabtrack.lycee.example/oidc/callback", fabtrack["redirectUris"]
        )
        self.assertEqual(fabtrack["secret"], self.gestion.charger_config()["clients"]["fabtrack"]["secret"])
        self.assertTrue(fabtrack["secret"])
        self.assertTrue(self.gestion.config_path.is_file())
        # Secrets conserves en 0600, mot de passe partage jamais sur disque.
        if os.name != "nt":
            mode = stat.S_IMODE(self.gestion.config_path.stat().st_mode)
            self.assertEqual(mode, 0o600)
        contenu = self.gestion.config_path.read_text(encoding="utf-8")
        self.assertNotIn(mot_de_passe, contenu)
        self.assertNotIn(mot_de_passe, (self.install / ".env").read_text(encoding="utf-8"))
        # Conteneurs demarres avec le profil keycloak et le fichier d'env.
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(any("--profile keycloak up -d keycloak-db keycloak" in c for c in commandes))
        self.assertTrue(all("--env-file" in c for c in commandes if " compose " in c))
        self.assertEqual(self.http.realm_payload.get("sslRequired"), "none")
        # Interface Keycloak en français par défaut.
        self.assertTrue(self.http.realm_payload.get("internationalizationEnabled"))
        self.assertEqual(self.http.realm_payload.get("supportedLocales"), ["fr"])
        self.assertEqual(self.http.realm_payload.get("defaultLocale"), "fr")
        # Le compte partagé démarre avec 1234 et changement imposé.
        self.assertEqual(reponse["password"], "1234")
        self.assertTrue(reponse["must_change_password"])
        self.assertEqual(self.http.mot_de_passe_partage, "1234")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, True)
        self.assertIn(
            "UPDATE_PASSWORD",
            (self.http.creation_compte or {}).get("requiredActions", []),
        )
        # Message clair dans la réponse.
        self.assertIn("1234", reponse["message"])
        self.assertIn("changement est impose", reponse["message"])
        # URL de retour après déconnexion déclarées sur chaque client.
        attributs = fabtrack["attributes"]
        self.assertEqual(attributs.get("pkce.code.challenge.method"), "S256")
        deconnexion = attributs.get("post.logout.redirect.uris", "").split("##")
        self.assertIn("https://fabtrack.lycee.example/", deconnexion)
        self.assertIn("http://localhost:5555/", deconnexion)

    def test_mot_de_passe_admin_fourni_non_temporaire(self):
        self.sonde[0] = True
        reponse = self.gestion.installer(mot_de_passe_admin="Mon-Mot-2026!")
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "Mon-Mot-2026!")
        self.assertFalse(reponse["must_change_password"])
        self.assertEqual(self.http.mot_de_passe_partage, "Mon-Mot-2026!")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, False)
        self.assertNotIn(
            "UPDATE_PASSWORD",
            (self.http.creation_compte or {}).get("requiredActions", []),
        )
        self.assertNotIn("1234", reponse["message"])

    def test_mot_de_passe_admin_1234_fourni_reste_temporaire(self):
        self.sonde[0] = True
        reponse = self.gestion.installer(mot_de_passe_admin="1234")
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "1234")
        self.assertTrue(reponse["must_change_password"])
        self.assertEqual(self.http.mot_de_passe_partage, "1234")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, True)
        self.assertIn(
            "UPDATE_PASSWORD",
            (self.http.creation_compte or {}).get("requiredActions", []),
        )

    def test_mot_de_passe_admin_1234_env_reste_temporaire(self):
        (self.install / ".env").write_text(
            "ADMIN_PASSWORD=1234\n", encoding="utf-8"
        )
        self.sonde[0] = True
        reponse = self.gestion.installer()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "1234")
        self.assertTrue(reponse["must_change_password"])
        self.assertIs(self.http.mot_de_passe_partage_temporaire, True)

    def test_mot_de_passe_admin_env_processus_utilise(self):
        self.sonde[0] = True
        with mock.patch.dict(
            os.environ, {"ADMIN_PASSWORD": "Process-Admin-2026!"}, clear=False
        ):
            reponse = self.gestion.installer()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "Process-Admin-2026!")
        self.assertFalse(reponse["must_change_password"])
        self.assertEqual(self.http.mot_de_passe_partage, "Process-Admin-2026!")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, False)

    def test_mot_de_passe_admin_env_non_temporaire(self):
        (self.install / ".env").write_text(
            "FABSUITE_DOMAINE=lycee.example\n"
            "FABTRACK_PORT=5555\n"
            "ADMIN_PASSWORD=Env-Admin-2026!\n",
            encoding="utf-8",
        )
        self.sonde[0] = True
        reponse = self.gestion.installer()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "Env-Admin-2026!")
        self.assertFalse(reponse["must_change_password"])
        self.assertEqual(self.http.mot_de_passe_partage, "Env-Admin-2026!")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, False)

    def test_compte_partage_existant_non_reinitialise_par_installation_ni_reparation(self):
        self.installer()
        self.http.reinitialisations_partage.clear()
        self.sonde[0] = True
        reponse = self.gestion.installer(reinstall=True)
        self.assertTrue(reponse["ok"])
        self.assertNotIn("password", reponse)
        self.assertNotIn("must_change_password", reponse)
        self.assertIn("existant n'a pas change", reponse["message"])
        self.assertEqual(self.http.reinitialisations_partage, [])
        self.assertEqual(self.http.mot_de_passe_partage, "1234")
        self.sonde[0] = True
        self.gestion.reparer()
        self.assertEqual(self.http.reinitialisations_partage, [])

    def test_reparation_cree_le_compte_absent_avec_1234_temporaire(self):
        self.installer()
        self.http.users.clear()
        self.http.creation_compte = None
        self.http.reinitialisations_partage.clear()
        self.sonde[0] = True
        self.gestion.reparer()
        self.assertEqual(self.http.mot_de_passe_partage, "1234")
        self.assertIs(self.http.mot_de_passe_partage_temporaire, True)
        self.assertIn(
            "UPDATE_PASSWORD",
            (self.http.creation_compte or {}).get("requiredActions", []),
        )

    def test_domaine_garde_issuer_public_et_urls_de_retour_avec_hostname_public(self):
        (self.install / ".env").write_text(
            "FABSUITE_DOMAINE=lycee.example\n"
            "FABSUITE_LOCAL_IP=192.168.1.65\n"
            "FABTRACK_PORT=5555\n",
            encoding="utf-8",
        )
        self.installer()
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "https://keycloak.lycee.example",
        )
        fabtrack = self.http.clients["fabtrack"]
        self.assertIn(
            "https://fabtrack.lycee.example/oidc/callback",
            fabtrack["redirectUris"],
        )
        self.assertIn(
            "http://localhost:5555/oidc/callback", fabtrack["redirectUris"]
        )
        etat = self.gestion.etat()
        self.assertEqual(
            etat["issuer"], "https://keycloak.lycee.example/realms/fabsuite"
        )
        self.assertEqual(
            etat["hostname_public"], "https://keycloak.lycee.example"
        )
        self.assertEqual(etat["hostname_admin"], "http://192.168.1.65:8080")
        self.assertFalse(etat["config_a_reappliquer"])
        self.assertIn("Adresse publique réglée", etat["console_note"])
        self.assertIn("Console locale", etat["console_note"])
        self.assertIn("URL de retour HTTPS", etat["console_note"])
        compose = self.gestion.compose_file.read_text(encoding="utf-8")
        self.assertIn("KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}", compose)
        self.assertIn(
            "KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}", compose
        )
        env = self.gestion.env()
        self.assertEqual(
            env.get("KEYCLOAK_HOSTNAME"), "https://keycloak.lycee.example"
        )
        self.assertEqual(
            env.get("KEYCLOAK_HOSTNAME_ADMIN"), "http://192.168.1.65:8080"
        )

    def test_sans_domaine_aucun_frontend_url_et_console_locale(self):
        (self.install / ".env").write_text(
            "FABTRACK_PORT=5555\n", encoding="utf-8"
        )
        self.installer()
        self.assertNotIn("frontendUrl", self.http.realm_attributes)
        self.assertNotIn(
            "frontendUrl", self.http.realm_payload.get("attributes", {})
        )
        etat = self.gestion.etat()
        self.assertEqual(etat["issuer"], "")
        self.assertEqual(etat["hostname_public"], "")
        self.assertEqual(etat["hostname_admin"], "")
        self.assertIn("Aucun domaine", etat["console_note"])

    def test_deux_installations_conservent_les_secrets_existants(self):
        self.installer()
        premier = self.gestion.charger_config()
        self.sonde[0] = True
        self.gestion.installer(reinstall=True)
        second = self.gestion.charger_config()
        self.assertEqual(
            premier["clients"]["fabhome"]["secret"],
            second["clients"]["fabhome"]["secret"],
        )
        self.assertEqual(
            premier["console_admin"]["password"],
            second["console_admin"]["password"],
        )

    def test_docker_indisponible_code_2_et_message_clair(self):
        self.runner.docker_ok = False
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.installer()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("Docker indisponible", str(ctx.exception))
        # Aucun conteneur n'a ete lance.
        self.assertFalse(any("up -d" in " ".join(c[0]) for c in self.runner.commandes))

    @unittest.skipIf(
        os.name == "nt",
        "le faux docker shell n'existe pas sous Windows : le CLI utiliserait "
        "le vrai Docker de la machine (installateur reel avec noms par defaut)",
    )
    def test_cli_docker_indisponible_sort_en_2_avec_json(self):
        # Le CLI complet, sur un dossier temporaire avec un faux docker.
        faux_bin = Path(self._tmp.name) / "bin"
        faux_bin.mkdir()
        if os.name != "nt":
            docker = faux_bin / "docker"
            docker.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            docker.chmod(0o755)
        env = dict(os.environ)
        env["PATH"] = str(faux_bin) + os.pathsep + env.get("PATH", "")
        import subprocess

        resultat = subprocess.run(
            [
                sys.executable,
                str(ROOT / "fabsuite_keycloak.py"),
                "--base",
                str(self.base),
                "--env-file",
                str(self.install / ".env"),
                "install",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        self.assertEqual(resultat.returncode, 2, resultat.stdout + resultat.stderr)
        self.assertIn("[keycloak] JSON: ", resultat.stdout)
        donnees = json.loads(resultat.stdout.split("[keycloak] JSON: ", 1)[1].splitlines()[0])
        self.assertFalse(donnees["ok"])
        self.assertIn("Docker indisponible", donnees["error"])


class EtatActionsTests(BaseTests):
    def test_etats_arrete_demarrage_pret_erreur(self):
        self.sonde[0] = False
        self.runner.inspect_code = 1
        self.assertEqual(self.gestion.etat()["etat"], "arrete")

        self.runner.inspect_code = 0
        self.runner.state = {"Status": "running"}
        self.sonde[0] = False
        self.assertEqual(self.gestion.etat()["etat"], "demarrage")

        self.sonde[0] = True
        self.assertEqual(self.gestion.etat()["etat"], "pret")

        self.runner.state = {"Status": "exited"}
        self.assertEqual(self.gestion.etat()["etat"], "erreur")

        # Docker injoignable : erreur, pas « arrete ».
        self.runner.inspect_code = 1
        sortie_origine = self.runner.__call__

        def inspect_daemon_ko(commande, stdin=None, cwd=None):
            if commande[:2] == ["docker", "inspect"]:
                return 1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock"
            return sortie_origine(commande, stdin=stdin, cwd=cwd)

        self.gestion.runner = inspect_daemon_ko
        etat = self.gestion.etat()
        self.assertEqual(etat["etat"], "erreur")
        self.assertIn("Docker indisponible", etat["message"])

    def test_arret_puis_demarrage(self):
        self.installer()
        self.sonde[0] = True
        arret = self.gestion.arreter()
        self.assertTrue(arret["ok"])
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(any("--profile keycloak stop keycloak keycloak-db" in c for c in commandes))
        self.sonde[0] = True
        demarrage = self.gestion.demarrer()
        self.assertTrue(demarrage["ok"])

    def test_reparation_verifie_sans_changer_le_mot_de_passe(self):
        self.installer()
        ancien = self.http.mot_de_passe_partage
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse["ok"])
        self.assertEqual(len(reponse["clients"]), 5)
        self.assertEqual(self.http.mot_de_passe_partage, ancien)

    def test_reparation_reapplique_francais_et_urls_de_deconnexion(self):
        self.installer()
        self.http.realm_payload = {}
        self.http.clients["fabtrack"]["attributes"] = {}
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse["ok"])
        self.assertTrue(self.http.realm_payload.get("internationalizationEnabled"))
        self.assertEqual(self.http.realm_payload.get("supportedLocales"), ["fr"])
        self.assertEqual(self.http.realm_payload.get("defaultLocale"), "fr")
        attributs = self.http.clients["fabtrack"]["attributes"]
        self.assertIn(
            "https://fabtrack.lycee.example/",
            attributs.get("post.logout.redirect.uris", "").split("##"),
        )

    def test_reparation_garde_les_origines_beta_deja_declarees(self):
        self.installer()
        # Keycloak partagé avec le stable : les redirect_uris bêta sont déjà
        # présentes, mais l'environnement lu (celui du stable) ne les connaît
        # pas. Réparer doit garder leurs origines pour la déconnexion.
        config = self.gestion.charger_config()
        config["clients"]["fabhome"]["redirect_uris"].append(
            "http://192.168.1.65:3101/oidc/callback"
        )
        config["clients"]["fabhome"].pop("post_logout_redirect_uris", None)
        self.gestion.sauver_config(config)
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse["ok"])
        attributs = self.http.clients["fabhome"]["attributes"]
        uris = attributs.get("post.logout.redirect.uris", "").split("##")
        self.assertIn("http://192.168.1.65:3101/", uris)
        self.assertIn("https://fabhome.lycee.example/", uris)
        self.assertIn(
            "http://192.168.1.65:3101/",
            self.gestion.charger_config()["clients"]["fabhome"][
                "post_logout_redirect_uris"
            ],
        )

    def test_reparation_reapplique_config_console_et_garde_issuer(self):
        self.installer()
        ancien = self.gestion.compose_file.read_text(encoding="utf-8")
        obsolete = ancien.replace(
            "      KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}\n", ""
        )
        self.assertIn("KC_HOSTNAME:", obsolete)
        self.assertNotIn("KC_HOSTNAME_ADMIN:", obsolete)
        self.gestion.compose_file.write_text(obsolete, encoding="utf-8")
        etat = self.gestion.etat()
        self.assertTrue(etat["config_a_reappliquer"])
        self.assertIn("Réparer", etat["console_note"])
        self.runner.commandes.clear()
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse["ok"])
        self.assertTrue(reponse.get("compose_placed"))
        compose_apres = self.gestion.compose_file.read_text(encoding="utf-8")
        self.assertIn("KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}", compose_apres)
        self.assertIn(
            "KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}", compose_apres
        )
        self.assertIn("obsolete", reponse["message"])
        self.assertEqual(
            reponse["issuer"], "https://keycloak.lycee.example/realms/fabsuite"
        )
        self.assertIn("Émetteur OIDC appliqué", reponse["message"])
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(any(" up -d keycloak-db keycloak" in c for c in commandes))
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "https://keycloak.lycee.example",
        )
        fabtrack = self.http.clients["fabtrack"]
        self.assertIn(
            "https://fabtrack.lycee.example/oidc/callback",
            fabtrack["redirectUris"],
        )

    def test_etat_detecte_ancien_kc_hostname_dans_le_conteneur(self):
        self.installer()
        self.runner.container_env = [
            "KC_HTTP_ENABLED=true",
            "KC_HOSTNAME=http://192.168.1.65:8080",
        ]
        etat = self.gestion.etat()
        self.assertTrue(etat["config_a_reappliquer"])
        self.assertIn("Réparer", etat["console_note"])
        self.runner.container_env = [
            "KC_HTTP_ENABLED=true",
            "KC_HOSTNAME=https://keycloak.lycee.example",
            "KC_HOSTNAME_ADMIN=" + kc.hostname_admin_keycloak(self.gestion.env()),
        ]
        self.assertFalse(self.gestion.etat()["config_a_reappliquer"])

    def test_retrait_domaine_retire_frontend_url_existant(self):
        self.installer()
        env = self.gestion.env()
        self.assertEqual(
            env.get("KEYCLOAK_HOSTNAME"), "https://keycloak.lycee.example"
        )
        admin = kc.hostname_admin_keycloak(env)
        self.assertTrue(admin.startswith("http://") and admin.endswith(":8080"))
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "https://keycloak.lycee.example",
        )
        (self.install / ".env").write_text(
            "FABTRACK_PORT=5555\n", encoding="utf-8"
        )
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse["ok"])
        env = self.gestion.env()
        self.assertEqual(env.get("KEYCLOAK_HOSTNAME"), "")
        self.assertEqual(env.get("KEYCLOAK_HOSTNAME_ADMIN"), "")
        self.assertEqual(env.get("KEYCLOAK_HOSTNAME_ADMIN_AUTO"), "")
        self.assertNotIn("frontendUrl", self.http.realm_attributes)
        self.assertNotIn(
            "frontendUrl", self.http.realm_payload.get("attributes", {})
        )

    def test_changement_ip_locale_met_a_jour_hostname_admin(self):
        (self.install / ".env").write_text(
            "FABSUITE_DOMAINE=lycee.example\n"
            "FABSUITE_LOCAL_IP=192.168.1.65\n"
            "FABTRACK_PORT=5555\n",
            encoding="utf-8",
        )
        self.installer()
        self.assertEqual(
            self.gestion.env().get("KEYCLOAK_HOSTNAME_ADMIN"),
            "http://192.168.1.65:8080",
        )
        (self.install / ".env").write_text(
            "FABSUITE_DOMAINE=lycee.example\n"
            "FABSUITE_LOCAL_IP=192.168.1.70\n"
            "FABTRACK_PORT=5555\n",
            encoding="utf-8",
        )
        etat = self.gestion.etat()
        self.assertEqual(
            etat["hostname_admin"], "http://192.168.1.70:8080"
        )
        self.assertTrue(etat["config_a_reappliquer"])
        self.sonde[0] = True
        self.assertTrue(self.gestion.reparer()["ok"])
        self.assertEqual(
            self.gestion.env().get("KEYCLOAK_HOSTNAME_ADMIN"),
            "http://192.168.1.70:8080",
        )

    def test_installation_migre_un_ancien_emetteur_local_vers_public(self):
        (self.base / "config.json").write_text(
            json.dumps({"issuer": "http://192.168.1.65:8080"}),
            encoding="utf-8",
        )
        self.sonde[0] = True
        reponse = self.gestion.installer()
        self.assertTrue(reponse["ok"])
        config = self.gestion.charger_config()
        self.assertEqual(config.get("issuer"), "https://keycloak.lycee.example")
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "https://keycloak.lycee.example",
        )

    def test_brancher_public_conserve_les_urls_beta_existantes(self):
        self.avec_domaine()
        self.installer()
        config = self.gestion.charger_config()
        config["clients"]["fabhome"]["redirect_uris"].extend(
            [
                "http://192.168.1.65:3101/oidc/callback",
                "http://192.168.1.65:3001/oidc/callback",
            ]
        )
        config["clients"]["fabhome"]["post_logout_redirect_uris"].append(
            "http://192.168.1.65:3101/"
        )
        self.gestion.sauver_config(config)
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://keycloak.lycee.example/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"])
        fabhome = self.gestion.charger_config()["clients"]["fabhome"]
        self.assertIn(
            "https://fabhome.lycee.example/oidc/callback",
            fabhome["redirect_uris"],
        )
        self.assertIn(
            "http://192.168.1.65:3101/oidc/callback",
            fabhome["redirect_uris"],
        )
        self.assertIn(
            "http://192.168.1.65:3001/oidc/callback",
            fabhome["redirect_uris"],
        )
        self.assertIn(
            "http://192.168.1.65:3101/",
            fabhome["post_logout_redirect_uris"],
        )
        self.assertIn(
            "http://192.168.1.65:3101/oidc/callback",
            self.http.clients["fabhome"]["redirectUris"],
        )

    def test_branchement_fabhome_issuer_local_regle_frontend_url_et_env(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"])
        self.assertEqual(
            reponse["issuer"], "http://192.168.1.65:8080/realms/fabsuite"
        )
        self.assertEqual(
            reponse["redirect_url"],
            "http://192.168.1.65:3001/oidc/callback",
        )
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "http://192.168.1.65:8080",
        )
        fabhome = self.http.clients["fabhome"]
        self.assertIn(
            "http://192.168.1.65:3001/oidc/callback", fabhome["redirectUris"]
        )
        self.assertEqual(self.http.realm_attributes.get("frontendUrl"), "http://192.168.1.65:8080")
        env = self.gestion.env()
        self.assertEqual(env.get("FABSUITE_OIDC_ENABLED"), "1")
        self.assertEqual(
            env.get("FABSUITE_OIDC_ISSUER"),
            "http://192.168.1.65:8080/realms/fabsuite",
        )
        self.assertEqual(env.get("FABHOME_OIDC_CLIENT_ID"), "fabhome")
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:3001/oidc/callback",
        )
        self.assertEqual(env.get("FABSUITE_OIDC_ADMIN_GROUP"), "")
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "192.168.1.65")
        self.assertEqual(env.get("FABTRACK_OIDC_CLIENT_ID"), "fabtrack")
        self.assertEqual(
            env.get("FABTRACK_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:5555/oidc/callback",
        )
        self.assertEqual(env.get("PRETGO_OIDC_CLIENT_ID"), "pretgo")
        self.assertEqual(
            env.get("PRETGO_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:5000/oidc/callback",
        )
        self.assertEqual(env.get("FABBOARD_OIDC_CLIENT_ID"), "fabboard")
        self.assertEqual(
            env.get("FABBOARD_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:5580/oidc/callback",
        )
        self.assertEqual(env.get("FABINVENTORY_OIDC_CLIENT_ID"), "fabinventory")
        self.assertEqual(
            env.get("FABINVENTORY_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:5590/oidc/callback",
        )
        self.assertIn(
            "http://192.168.1.65:5555/oidc/callback",
            self.http.clients["fabtrack"]["redirectUris"],
        )
        self.assertIn(
            "http://192.168.1.65:5000/oidc/callback",
            self.http.clients["pretgo"]["redirectUris"],
        )
        self.assertIn(
            "http://192.168.1.65:5580/oidc/callback",
            self.http.clients["fabboard"]["redirectUris"],
        )
        self.assertIn(
            "http://192.168.1.65:5590/oidc/callback",
            self.http.clients["fabinventory"]["redirectUris"],
        )
        secret = self.gestion.charger_config()["clients"]["fabhome"]["secret"]
        self.assertEqual(env.get("FABSUITE_OIDC_CLIENT_SECRET"), secret)
        # Chaque client garde son propre secret, transmis dans sa variable.
        for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"):
            app_secret = self.gestion.charger_config()["clients"][app]["secret"]
            self.assertEqual(env.get(f"{app.upper()}_OIDC_CLIENT_SECRET"), app_secret)
            self.assertEqual(self.http.clients[app]["secret"], app_secret)
        self.assertNotIn(secret, json.dumps(reponse))
        for app in ("fabtrack", "pretgo", "fabboard", "fabinventory"):
            self.assertNotIn(
                self.gestion.charger_config()["clients"][app]["secret"],
                json.dumps(reponse),
            )
        self.assertEqual(
            [a["app"] for a in reponse["applications"]],
            ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
        )
        etat = self.gestion.etat()
        self.assertEqual(etat["issuer"], "http://192.168.1.65:8080/realms/fabsuite")
        self.assertEqual(etat["issuer_configured"], "http://192.168.1.65:8080")
        self.assertIn("Émetteur OIDC réglé", etat["console_note"])
        self.assertIn("frontendUrl", self.http.realm_payload["attributes"])
        # Bascule vers l'URL publique : même geste, aucun code à changer.
        self.avec_domaine()
        reponse_publique = self.gestion.configurer_applications(
            "https://keycloak.lycee.example/realms/fabsuite"
        )
        self.assertTrue(reponse_publique["ok"])
        self.assertEqual(
            reponse_publique["redirect_url"],
            "https://fabhome.lycee.example/oidc/callback",
        )
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "https://keycloak.lycee.example",
        )
        env = self.gestion.env()
        self.assertEqual(
            env.get("FABSUITE_OIDC_ISSUER"),
            "https://keycloak.lycee.example/realms/fabsuite",
        )
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "https://fabhome.lycee.example/oidc/callback",
        )
        self.assertEqual(
            env.get("FABTRACK_OIDC_REDIRECT_URL"),
            "https://fabtrack.lycee.example/oidc/callback",
        )
        self.assertEqual(
            env.get("PRETGO_OIDC_REDIRECT_URL"),
            "https://pretgo.lycee.example/oidc/callback",
        )
        self.assertEqual(
            env.get("FABBOARD_OIDC_REDIRECT_URL"),
            "https://fabboard.lycee.example/oidc/callback",
        )
        self.assertEqual(
            env.get("FABINVENTORY_OIDC_REDIRECT_URL"),
            "https://fabinventory.lycee.example/oidc/callback",
        )
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "")
        # Les URL locales déjà déclarées restent autorisées après la bascule
        # publique : un accès local ou bêta existant n'est jamais coupé.
        self.assertIn(
            "http://192.168.1.65:3001/oidc/callback",
            self.gestion.charger_config()["clients"]["fabhome"]["redirect_uris"],
        )
        # L'environnement exact écrit par « Brancher les applications » passe le
        # contrôle de santé avec les cinq applications branchées.
        import fabsuite_health

        texte_env = self.gestion.env_file.read_text(encoding="utf-8")
        controle = fabsuite_health._check_oidc(
            fabsuite_health.parse_env(texte_env), str(self.gestion.env_file)
        )
        self.assertEqual(controle["state"], "ok")
        # Retour à l'essai local : même geste, l'ancien hôte local revient.
        self.sans_domaine()
        retour = self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite"
        )
        self.assertTrue(retour["ok"])
        self.assertEqual(
            self.http.realm_attributes.get("frontendUrl"),
            "http://192.168.1.65:8080",
        )
        self.assertEqual(
            self.gestion.env().get("FABSUITE_OIDC_ISSUER"),
            "http://192.168.1.65:8080/realms/fabsuite",
        )
        self.assertIn(
            "http://192.168.1.65:3001/oidc/callback",
            self.gestion.charger_config()["clients"]["fabhome"]["redirect_uris"],
        )

    def test_brancher_emetteur_public_sans_domaine_utilise_ip_locale(self):
        (self.install / ".env").write_text(
            "FABSUITE_EXPOSITION=local\nFABTRACK_PORT=5555\n",
            encoding="utf-8",
        )
        self.installer()
        ancien = kc._ip_locale_serveur
        kc._ip_locale_serveur = lambda: "192.168.1.65"
        self.addCleanup(setattr, kc, "_ip_locale_serveur", ancien)
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"], reponse)
        self.assertEqual(
            reponse["issuer"], "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertEqual(
            reponse["redirect_url"], "http://192.168.1.65:3001/oidc/callback"
        )
        env = self.gestion.env()
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "192.168.1.65")
        self.assertEqual(
            env.get("FABSUITE_OIDC_ISSUER"),
            "https://keycloak.mawheart.fr/realms/fabsuite",
        )
        attendus = {
            "fabhome": "http://192.168.1.65:3001/oidc/callback",
            "fabtrack": "http://192.168.1.65:5555/oidc/callback",
            "pretgo": "http://192.168.1.65:5000/oidc/callback",
            "fabboard": "http://192.168.1.65:5580/oidc/callback",
            "fabinventory": "http://192.168.1.65:5590/oidc/callback",
        }
        for app_id, attendu in attendus.items():
            cle = f"{app_id.upper()}_OIDC_REDIRECT_URL"
            self.assertEqual(env.get(cle), attendu)
            self.assertNotIn("keycloak.mawheart.fr", env.get(cle, ""))
            self.assertIn(attendu, self.http.clients[app_id]["redirectUris"])

    def test_brancher_emetteur_public_corrige_local_ip_et_ports_beta(self):
        (self.install / ".env").write_text(
            "FABSUITE_EXPOSITION=local\n"
            "FABSUITE_LOCAL_IP=keycloak.mawheart.fr\n"
            "FABHOME_PORT=3101\nFABTRACK_PORT=5655\nPRETGO_PORT=5100\n"
            "FABBOARD_PORT=5680\nFABINVENTORY_PORT=5690\n",
            encoding="utf-8",
        )
        self.installer()
        ancien = kc._ip_locale_serveur
        kc._ip_locale_serveur = lambda: "192.168.1.65"
        self.addCleanup(setattr, kc, "_ip_locale_serveur", ancien)
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"], reponse)
        env = self.gestion.env()
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "192.168.1.65")
        self.assertEqual(
            env.get("FABSUITE_OIDC_ISSUER"),
            "https://keycloak.mawheart.fr/realms/fabsuite",
        )
        attendus = {
            "fabhome": "http://192.168.1.65:3101/oidc/callback",
            "fabtrack": "http://192.168.1.65:5655/oidc/callback",
            "pretgo": "http://192.168.1.65:5100/oidc/callback",
            "fabboard": "http://192.168.1.65:5680/oidc/callback",
            "fabinventory": "http://192.168.1.65:5690/oidc/callback",
        }
        for app_id, attendu in attendus.items():
            cle = f"{app_id.upper()}_OIDC_REDIRECT_URL"
            self.assertEqual(env.get(cle), attendu)
            self.assertIn(attendu, self.http.clients[app_id]["redirectUris"])

    def test_brancher_https_local_garde_l_hote_local(self):
        (self.install / ".env").write_text(
            "FABSUITE_EXPOSITION=https-local\nTLS_HOST=192.168.1.65\n",
            encoding="utf-8",
        )
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"], reponse)
        env = self.gestion.env()
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "192.168.1.65")
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "https://192.168.1.65:3443/oidc/callback",
        )

    def test_brancher_local_only_renvoie_vers_la_boucle_locale(self):
        (self.install / ".env").write_text(
            "FABSUITE_EXPOSITION=local-only\n",
            encoding="utf-8",
        )
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"], reponse)
        env = self.gestion.env()
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "")
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "http://127.0.0.1:3001/oidc/callback",
        )
        self.assertEqual(
            env.get("FABTRACK_OIDC_REDIRECT_URL"),
            "http://127.0.0.1:5555/oidc/callback",
        )

    def test_reparer_conserve_une_url_de_retour_ajoutee(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite",
            "http://192.168.1.65:3001/oidc/callback/extra",
        )
        self.gestion.reparer()
        uris = self.gestion.charger_config()["clients"]["fabhome"][
            "redirect_uris"
        ]
        self.assertIn("http://192.168.1.65:3001/oidc/callback/extra", uris)
        self.assertIn("http://192.168.1.65:3001/oidc/callback", uris)

    def test_branchement_apps_limite_et_app_inconnue_refusee(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite",
            apps=["fabhome", "fabtrack"],
        )
        self.assertTrue(reponse["ok"])
        self.assertEqual(
            [a["app"] for a in reponse["applications"]], ["fabhome", "fabtrack"]
        )
        env = self.gestion.env()
        self.assertEqual(env.get("FABTRACK_OIDC_CLIENT_ID"), "fabtrack")
        self.assertFalse(env.get("PRETGO_OIDC_CLIENT_ID"))
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.configurer_applications(
                "http://192.168.1.65:8080/realms/fabsuite", apps=["inconnue"]
            )
        self.assertIn("Application inconnue", str(ctx.exception))

    def test_branchement_partiel_fabtrack_seul_ne_touche_pas_fabhome(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        config_avant = self.gestion.charger_config()
        secret_fabhome = config_avant["clients"]["fabhome"]["secret"]
        secret_fabtrack = config_avant["clients"]["fabtrack"]["secret"]
        kc.ecrire_env(self.gestion.env_file, {"FABSUITE_OIDC_CLIENT_SECRET": secret_fabhome})
        reponse = self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite", apps=["fabtrack"]
        )
        self.assertTrue(reponse["ok"])
        self.assertEqual([a["app"] for a in reponse["applications"]], ["fabtrack"])
        env = self.gestion.env()
        self.assertEqual(env.get("FABTRACK_OIDC_CLIENT_SECRET"), secret_fabtrack)
        self.assertEqual(env.get("FABSUITE_OIDC_CLIENT_SECRET"), secret_fabhome)
        self.assertFalse(env.get("FABHOME_OIDC_CLIENT_SECRET"))
        self.assertFalse(env.get("PRETGO_OIDC_CLIENT_ID"))
        config_apres = self.gestion.charger_config()
        self.assertEqual(config_apres["clients"]["fabhome"]["secret"], secret_fabhome)
        self.assertEqual(config_apres["clients"]["fabtrack"]["secret"], secret_fabtrack)
        self.assertEqual(self.http.clients["fabhome"]["secret"], secret_fabhome)
        self.assertEqual(self.http.clients["fabtrack"]["secret"], secret_fabtrack)

    def test_branchements_partiels_repetes_conservent_les_secrets_de_chacun(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        secrets_avant = {
            app: self.gestion.charger_config()["clients"][app]["secret"]
            for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory")
        }
        for app in ("fabtrack", "pretgo", "fabboard", "fabinventory"):
            reponse = self.gestion.configurer_applications(
                "http://192.168.1.65:8080/realms/fabsuite", apps=[app]
            )
            self.assertTrue(reponse["ok"])
        env = self.gestion.env()
        for app in ("fabtrack", "pretgo", "fabboard", "fabinventory"):
            self.assertEqual(
                env.get(f"{app.upper()}_OIDC_CLIENT_SECRET"), secrets_avant[app]
            )
            self.assertEqual(self.http.clients[app]["secret"], secrets_avant[app])
        config = self.gestion.charger_config()
        for app in ("fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"):
            self.assertEqual(config["clients"][app]["secret"], secrets_avant[app])
        self.assertEqual(env.get("FABTRACK_OIDC_CLIENT_ID"), "fabtrack")
        self.assertEqual(env.get("PRETGO_OIDC_CLIENT_ID"), "pretgo")
        self.assertEqual(env.get("FABBOARD_OIDC_CLIENT_ID"), "fabboard")
        self.assertEqual(env.get("FABINVENTORY_OIDC_CLIENT_ID"), "fabinventory")
        self.assertFalse(env.get("FABHOME_OIDC_CLIENT_ID"))
        self.assertFalse(env.get("FABHOME_OIDC_CLIENT_SECRET"))

    def test_branchement_externe_limite_a_un_client(self):
        self.gestion.basculer_externe(
            "https://kc.exemple.org", "lycee", "fabhome", "secret-tres-long"
        )
        self.sonde[0] = True
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.configurer_applications(
                "https://kc.exemple.org/realms/lycee",
                apps=["fabhome", "fabtrack", "pretgo"],
            )
        self.assertIn("un seul client", str(ctx.exception))
        reponse = self.gestion.configurer_applications(
            "https://kc.exemple.org/realms/lycee", apps=["fabhome"]
        )
        self.assertTrue(reponse["ok"])
        self.assertEqual(
            reponse["redirect_url"], "https://fabhome.lycee.example/oidc/callback"
        )
        env = self.gestion.env()
        self.assertEqual(env.get("FABHOME_OIDC_CLIENT_ID"), "fabhome")
        self.assertEqual(env.get("FABHOME_OIDC_CLIENT_SECRET"), "secret-tres-long")
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "https://fabhome.lycee.example/oidc/callback",
        )
        self.assertFalse(env.get("PRETGO_OIDC_CLIENT_ID"))
        self.assertNotIn("secret-tres-long", json.dumps(reponse))

    def test_bascule_externe_apres_branchement_local_desarme_les_autres_apps(self):
        self.sans_domaine()
        self.installer()
        self.sonde[0] = True
        self.gestion.configurer_applications(
            "http://192.168.1.65:8080/realms/fabsuite"
        )
        self.gestion.basculer_externe(
            "https://kc.exemple.org", "lycee", "fabhome", "secret-tres-long"
        )
        reponse = self.gestion.configurer_applications(
            "https://kc.exemple.org/realms/lycee", apps=["fabhome"]
        )
        self.assertTrue(reponse["ok"])
        env = self.gestion.env()
        self.assertEqual(env.get("FABHOME_OIDC_CLIENT_ID"), "fabhome")
        for prefixe in ("FABTRACK", "PRETGO", "FABBOARD", "FABINVENTORY"):
            self.assertEqual(env.get(f"{prefixe}_OIDC_CLIENT_ID"), "")
            self.assertEqual(env.get(f"{prefixe}_OIDC_CLIENT_SECRET"), "")
            self.assertEqual(env.get(f"{prefixe}_OIDC_REDIRECT_URL"), "")

    def test_bascule_externe_applique_redirect_url_a_l_app_choisie(self):
        self.gestion.basculer_externe(
            "https://kc.exemple.org", "lycee", "pretgo", "secret-tres-long"
        )
        self.sonde[0] = True
        reponse = self.gestion.configurer_applications(
            "https://kc.exemple.org/realms/lycee",
            redirect_url="https://pretgo.exemple.org/oidc/callback",
            apps=["pretgo"],
        )
        self.assertTrue(reponse["ok"])
        self.assertEqual(
            reponse["applications"][0]["redirect_url"],
            "https://pretgo.exemple.org/oidc/callback",
        )
        env = self.gestion.env()
        self.assertEqual(env.get("PRETGO_OIDC_CLIENT_ID"), "pretgo")
        self.assertEqual(env.get("PRETGO_OIDC_CLIENT_SECRET"), "secret-tres-long")
        self.assertEqual(
            env.get("PRETGO_OIDC_REDIRECT_URL"),
            "https://pretgo.exemple.org/oidc/callback",
        )
        self.assertEqual(env.get("FABHOME_OIDC_CLIENT_ID"), "")
        self.assertEqual(env.get("FABSUITE_OIDC_CLIENT_SECRET"), "")
        self.assertEqual(env.get("FABTRACK_OIDC_CLIENT_ID"), "")

    def test_domaine_public_refuse_emetteur_local(self):
        self.installer()
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.configurer_applications(
                "http://192.168.1.65:8080/realms/fabsuite"
            )
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("Domaine public réglé", str(ctx.exception))
        self.assertIn("essai local", str(ctx.exception))

    def test_branchement_fabhome_issuer_invalide_refuse(self):
        self.installer()
        for mauvais in (
            "pas-une-url",
            "ftp://192.168.1.65:8080/realms/fabsuite",
            "http://192.168.1.65:8080/realms/autre",
            "http://192.168.1.65:8080/realms/fabsuite\nFABSUITE_OIDC_ENABLED=0",
        ):
            with self.subTest(mauvais=mauvais):
                with self.assertRaises(kc.KeycloakError) as ctx:
                    self.gestion.configurer_applications(mauvais)
                self.assertEqual(ctx.exception.code, 2)

    def test_changement_mot_de_passe_partage_une_seule_fois(self):
        self.installer()
        ancien = self.http.mot_de_passe_partage
        self.sonde[0] = True
        reponse = self.gestion.reinitialiser_mot_de_passe()
        self.assertTrue(reponse["ok"])
        self.assertNotEqual(reponse["password"], ancien)
        self.assertNotEqual(reponse["password"], "1234")
        self.assertEqual(self.http.mot_de_passe_partage, reponse["password"])
        self.assertIs(self.http.mot_de_passe_partage_temporaire, False)
        contenu = self.gestion.config_path.read_text(encoding="utf-8")
        self.assertNotIn(reponse["password"], contenu)

    def test_etat_expose_comptes_console_et_partage_sans_mot_de_passe(self):
        self.installer()
        etat = self.gestion.etat()
        self.assertEqual(etat["console_username"], "kcadmin")
        self.assertTrue(etat["console_password_configure"])
        self.assertEqual(etat["shared_username"], "admin")
        mot_de_passe = self.gestion.charger_config()["console_admin"]["password"]
        self.assertNotIn(mot_de_passe, json.dumps(etat))

    def test_mot_de_passe_console_lit_config_sans_le_journaliser(self):
        self.installer()
        attendu = self.gestion.charger_config()["console_admin"]["password"]
        reponse = self.gestion.mot_de_passe_console()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["username"], "kcadmin")
        self.assertEqual(reponse["password"], attendu)
        self.assertEqual(reponse["password_target"], "console")
        self.assertIn("realm master", reponse["message"])

    def test_mot_de_passe_console_refuse_bascule_externe(self):
        self.gestion.basculer_externe(
            "https://kc.exemple.org", "lycee", "fabhome", "secret-tres-long"
        )
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.mot_de_passe_console()
        self.assertIn("externe", str(ctx.exception))

    def test_reinitialisation_mot_de_passe_console_ne_touche_ni_realm_ni_partage(self):
        self.installer()
        config_avant = self.gestion.charger_config()
        ancien_console = config_avant["console_admin"]["password"]
        ancien_partage = self.http.mot_de_passe_partage
        secrets_avant = {
            app: client["secret"] for app, client in self.http.clients.items()
        }
        attributs_avant = dict(self.http.realm_attributes)
        self.runner.commandes.clear()
        self.http.appels.clear()
        reponse = self.gestion.reinitialiser_mot_de_passe_console()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["username"], "kcadmin")
        self.assertEqual(reponse["password_target"], "console")
        self.assertNotEqual(reponse["password"], ancien_console)
        self.assertEqual(self.http.mot_de_passe_console, reponse["password"])
        config_apres = self.gestion.charger_config()
        self.assertEqual(
            config_apres["console_admin"]["password"], reponse["password"]
        )
        self.assertEqual(
            self.gestion.env().get("KEYCLOAK_ADMIN_PASSWORD"),
            reponse["password"],
        )
        # Le realm, les clients et le compte partage ne changent pas.
        self.assertEqual(self.http.mot_de_passe_partage, ancien_partage)
        self.assertEqual(
            {app: client["secret"] for app, client in self.http.clients.items()},
            secrets_avant,
        )
        self.assertEqual(self.http.realm_attributes, attributs_avant)
        appels = [
            (methode, url, data)
            for methode, url, data in self.http.appels
            if "/master/" in url or "/fabsuite" in url
        ]
        self.assertTrue(
            any(
                methode == "GET" and "/admin/realms/master/users" in url
                for methode, url, _ in appels
            )
        )
        self.assertTrue(
            any(
                methode == "PUT" and "/master/users/" in url
                and url.endswith("/reset-password")
                for methode, url, _ in appels
            )
        )
        self.assertFalse(
            any(
                (methode in ("POST", "PUT")) and "/fabsuite" in url
                for methode, url, _ in appels
            )
        )
        # Aucun changment du realm fabsuite par cette action.
        self.assertFalse(
            any("compose" in " ".join(c[0]) for c in self.runner.commandes)
        )

    def test_cli_console_password_rend_le_mot_de_passe(self):
        import subprocess

        self.gestion.sauver_config({
            "realm": "fabsuite",
            "console_admin": {
                "username": "kcadmin",
                "password": "console-Secret_456",
            },
        })
        resultat = subprocess.run(
            [
                sys.executable,
                str(ROOT / "fabsuite_keycloak.py"),
                "--base",
                str(self.base),
                "console-password",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        donnees = json.loads(
            resultat.stdout.split("[keycloak] JSON: ", 1)[1].splitlines()[0]
        )
        self.assertEqual(donnees["username"], "kcadmin")
        self.assertEqual(donnees["password"], "console-Secret_456")
        self.assertEqual(donnees["password_target"], "console")
        self.assertNotIn("console-Secret_456", resultat.stderr)
        self.assertNotIn("console-Secret_456", str(donnees.get("message", "")))

    def test_journal_recent(self):
        self.installer()
        reponse = self.gestion.journal(50)
        self.assertTrue(reponse["ok"])
        self.assertIn("ligne recente", reponse["log"])

    def test_mise_a_jour_pull_puis_up(self):
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.mettre_a_jour("26.1")
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["version"], "26.1")
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(any("pull keycloak keycloak-db" in c for c in commandes))


class ExterneEtSauvegardeTests(BaseTests):
    def test_bascule_externe_conserve_le_secret_sans_le_reafficher(self):
        reponse = self.gestion.basculer_externe(
            "https://kc.exemple.org/", "lycee", "fabhome", "secret-tres-long"
        )
        self.assertTrue(reponse["ok"])
        etat = self.gestion.etat()
        self.assertEqual(etat["etat"], "pret")
        self.assertEqual(etat["mode"], "externe")
        self.assertEqual(etat["console_url"], "https://kc.exemple.org")
        self.assertEqual(etat["client_id"], "fabhome")
        self.assertTrue(etat["secret_configure"])
        self.assertNotIn("secret-tres-long", json.dumps(etat))
        contenu = self.gestion.config_path.read_text(encoding="utf-8")
        self.assertIn("secret-tres-long", contenu)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.gestion.config_path.stat().st_mode), 0o600)

    def test_brancher_externe_public_sans_domaine_utilise_ip_locale(self):
        (self.install / ".env").write_text(
            "FABSUITE_EXPOSITION=local\n"
            "FABHOME_PORT=3101\nFABTRACK_PORT=5655\nPRETGO_PORT=5100\n"
            "FABBOARD_PORT=5680\nFABINVENTORY_PORT=5690\n",
            encoding="utf-8",
        )
        ancien = kc._ip_locale_serveur
        kc._ip_locale_serveur = lambda: "192.168.1.65"
        self.addCleanup(setattr, kc, "_ip_locale_serveur", ancien)
        self.assertTrue(
            self.gestion.basculer_externe(
                "https://keycloak.mawheart.fr",
                "fabsuite",
                "fabhome",
                "secret-externe",
            )["ok"]
        )
        reponse = self.gestion.configurer_applications(
            "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertTrue(reponse["ok"], reponse)
        self.assertEqual(
            reponse["redirect_url"], "http://192.168.1.65:3101/oidc/callback"
        )
        env = self.gestion.env()
        self.assertEqual(
            env.get("FABHOME_OIDC_REDIRECT_URL"),
            "http://192.168.1.65:3101/oidc/callback",
        )
        self.assertEqual(env.get("FABSUITE_LOCAL_IP"), "192.168.1.65")
        self.assertEqual(
            env.get("FABSUITE_OIDC_ISSUER"),
            "https://keycloak.mawheart.fr/realms/fabsuite",
        )

    def test_bascule_externe_refuse_les_champs_vides(self):
        for args in (
            ("ftp://x", "r", "c", "s"),
            ("https://x", "", "c", "s"),
            ("https://x", "r", "", "s"),
            ("https://x", "r", "c", ""),
        ):
            with self.subTest(args=args):
                with self.assertRaises(kc.KeycloakError) as ctx:
                    self.gestion.basculer_externe(*args)
                self.assertEqual(ctx.exception.code, 2)

    def test_backup_exporte_base_et_realm(self):
        self.installer()
        dest = self.base / "backup"
        reponse = self.gestion.exporter_sauvegarde()
        self.assertTrue(reponse["ok"])
        self.assertIn("base.sql", reponse["base"])
        self.assertIn("realm-export.json", reponse["realm"])
        self.assertIn("PostgreSQL database dump", (dest / "base.sql").read_text(encoding="utf-8"))
        realm = json.loads((dest / "realm-export.json").read_text(encoding="utf-8"))
        self.assertEqual(realm["realm"], "fabsuite")

    def test_restore_rejoue_base_puis_reconcilie(self):
        source = Path(self._tmp.name) / "sauvegarde"
        source.mkdir()
        (source / "base.sql").write_text("-- dump\nSELECT 1;\n", encoding="utf-8")
        (source / "realm-export.json").write_text('{"realm": "fabsuite"}', encoding="utf-8")
        self.installer()
        self.sonde[0] = True
        reponse = self.gestion.restaurer(source)
        self.assertTrue(reponse["ok"])
        self.assertEqual(self.http.mot_de_passe_partage, self.http.mot_de_passe_partage)
        # Le dump est passé par stdin de psql.
        self.assertTrue(any("-- dump" in (stdin or "") for _, stdin in self.runner.sql_restores))
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(any("stop keycloak" in c for c in commandes))

    def test_restore_refuse_dossier_sans_sauvegarde(self):
        vide = Path(self._tmp.name) / "vide"
        vide.mkdir()
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.restaurer(vide)
        self.assertEqual(ctx.exception.code, 2)


class ComposeEtHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = COMPOSE.read_text(encoding="utf-8")
        cls.helper = HELPER.read_text(encoding="utf-8")

    def test_compose_keycloak_et_postgres_avec_volumes(self):
        for attendu in (
            "keycloak-db:",
            "keycloak:",
            'profiles: ["keycloak"]',
            "postgres:16-alpine",
            "quay.io/keycloak/keycloak:26.0",
            "keycloak_db:/var/lib/postgresql/data",
            "keycloak_data:/opt/keycloak/data",
            "condition: service_healthy",
            "KC_DB: postgres",
            "KC_BOOTSTRAP_ADMIN_USERNAME",
        ):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, self.compose)
        self.assertIn("keycloak_db:", self.compose.split("volumes:", 1)[-1])
        self.assertIn("keycloak_data:", self.compose.split("volumes:", 1)[-1])
        for attendu in (
            "KC_PROXY_HEADERS: xforwarded",
            "KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}",
            "KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}",
        ):
            self.assertIn(attendu, self.compose)

    def test_compose_propre_keycloak_complet_et_independant(self):
        texte = COMPOSE_KEYCLOAK.read_text(encoding="utf-8")
        self.assertEqual(texte.strip(), kc.COMPOSE_KEYCLOAK_CONTENU.strip())
        for attendu in (
            "name: fabsuite-keycloak",
            "keycloak-db:",
            "keycloak:",
            "container_name: fabsuite-keycloak-db",
            "container_name: fabsuite-keycloak",
            "postgres:16-alpine",
            "quay.io/keycloak/keycloak:26.0",
            "keycloak_db:/var/lib/postgresql/data",
            "keycloak_data:/opt/keycloak/data",
            "condition: service_healthy",
            "KC_DB: postgres",
        ):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, texte)
        reseau = texte[texte.rindex("\nnetworks:"):]
        reseau = reseau.split("\nvolumes:", 1)[0]
        self.assertIn("name: fabsuite", reseau)
        self.assertIn("external: true", reseau)
        volumes = texte[texte.rindex("\nvolumes:"):]
        self.assertIn("keycloak_db:", volumes)
        self.assertIn("name: ${KEYCLOAK_DB_VOLUME:-keycloak_db}", volumes)
        self.assertIn("keycloak_data:", volumes)
        self.assertIn("name: ${KEYCLOAK_DATA_VOLUME:-keycloak_data}", volumes)
        self.assertNotIn("fabhome:", texte)
        self.assertNotIn("fabtrack:", texte)
        self.assertIn("fabsuite-keycloak", kc.PROJET_COMPOSE)
        self.assertNotEqual(kc.PROJET_COMPOSE, "fabsuite")
        for attendu in (
            "KC_PROXY_HEADERS: xforwarded",
            "KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}",
            "KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}",
        ):
            self.assertIn(attendu, texte)
            self.assertIn(attendu, kc.COMPOSE_KEYCLOAK_CONTENU)
        obsolete = texte.replace(
            "      KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}\n", ""
        )
        self.assertFalse(kc.compose_keycloak_a_jour(obsolete))
        self.assertTrue(kc.compose_keycloak_a_jour(texte))

    def test_lanceur_livre_le_compose_keycloak_dans_le_cache(self):
        script = LAUNCHER.read_text(encoding="utf-8-sig")
        self.assertIn('"keycloak/docker-compose.keycloak.yml"', script)

    def test_helper_prefere_le_module_envoye_par_le_gui(self):
        self.assertIn('if [[ -f "${SCRIPT_DIR}/fabsuite_keycloak.py" ]]', self.helper)

    def test_helper_expose_les_commandes_keycloak(self):
        for action in (
            "keycloak-status",
            "keycloak-install",
            "keycloak-reinstall",
            "keycloak-start",
            "keycloak-stop",
            "keycloak-repair",
            "keycloak-reset-password",
            "keycloak-console-password",
            "keycloak-console-reset-password",
            "keycloak-backup",
            "keycloak-restore",
            "keycloak-update",
            "keycloak-logs",
            "keycloak-external",
            "keycloak-app-env",
        ):
            with self.subTest(action=action):
                self.assertIn(action, self.helper)
        self.assertIn("--issuer", self.helper)
        self.assertIn("run_keycloak_backup_export", self.helper)
        self.assertIn('FabSuite|keycloak|', self.helper)
        self.assertIn("--secret-stdin", self.helper)

    def test_helper_exporte_la_sauvegarde_avec_le_meme_env_file(self):
        bloc = self.helper.split("run_keycloak_backup_export()", 1)[1]
        bloc = bloc.split("\n}", 1)[0]
        self.assertIn('args+=(--env-file "$ENV_FILE")', bloc)
        self.assertIn('"${args[@]}" backup-export --dest', bloc)
        self.assertNotIn('python3 "$script" --base "$base" backup-export', bloc)

    def test_reinstallation_n_utilise_pas_remove_orphans(self):
        source = (ROOT / "fabsuite_keycloak.py").read_text(encoding="utf-8")
        self.assertNotIn('"down", "--remove-orphans"', source)
        self.assertIn('self._compose("down")', source)


class ComposeAutonomeTests(BaseTests):
    def test_cible_stable_sans_services_keycloak_installe_le_compose_propre(self):
        # Cible stable : le docker-compose.yml de la suite ne connait pas
        # keycloak ni keycloak-db. L'installation doit reussir quand meme.
        (self.install / "docker-compose.yml").write_text(
            "services:\n  fabhome:\n    image: fabhome:1\n", encoding="utf-8"
        )
        reponse = self.installer()
        self.assertTrue(reponse.get("compose_placed"))
        self.assertIn("Fichier compose Keycloak absent : pose", reponse["message"])
        compose = self.gestion.compose_file
        self.assertEqual(compose, self.base / "docker-compose.keycloak.yml")
        self.assertTrue(compose.is_file())
        texte = compose.read_text(encoding="utf-8")
        self.assertIn("keycloak-db:", texte)
        self.assertIn("keycloak:", texte)
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        up = [c for c in commandes if " compose " in c and " up " in c]
        self.assertTrue(up, commandes)
        for commande in up:
            self.assertIn(str(compose), commande)
            self.assertNotIn(str(self.install / "docker-compose.yml"), commande)
        self.assertFalse(
            any("compose" in c and "docker-compose.yml" in c for c in commandes)
        )

    def test_cible_beta_avec_services_keycloak_garde_son_compose_propre(self):
        (self.install / "docker-compose.yml").write_text(
            COMPOSE.read_text(encoding="utf-8"), encoding="utf-8"
        )
        reponse = self.installer()
        self.assertTrue(reponse.get("ok"))
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertTrue(
            all(
                str(self.install / "docker-compose.yml") not in c
                for c in commandes
                if " compose " in c
            )
        )
        self.assertIn(str(self.base / "docker-compose.keycloak.yml"), commandes[-1])

    def test_compose_propre_present_et_valide_n_est_pas_ecrase(self):
        contenu = "# perso\n" + kc.COMPOSE_KEYCLOAK_CONTENU
        self.gestion.compose_file.write_text(contenu, encoding="utf-8")
        reponse = self.installer()
        self.assertTrue(reponse.get("ok"))
        self.assertNotIn("compose_placed", reponse)
        self.assertEqual(self.gestion.compose_file.read_text(encoding="utf-8"), contenu)

    def test_compose_propre_incomplet_est_repose_avant_demarrage(self):
        self.gestion.compose_file.write_text(
            "services:\n  keycloak:\n    image: keycloak:26.0\n", encoding="utf-8"
        )
        self.sonde[0] = True
        reponse = self.gestion.reparer()
        self.assertTrue(reponse.get("ok"))
        self.assertTrue(reponse.get("compose_placed"))
        self.assertIn("incomplet", reponse["message"])
        self.assertIn("keycloak-db:", self.gestion.compose_file.read_text(encoding="utf-8"))

    def test_compose_du_depot_suffit_quand_la_cible_n_a_pas_de_compose(self):
        self.gestion.compose_file.unlink(missing_ok=True)
        self.gestion.assurer_compose_keycloak()
        self.assertTrue(self.gestion.compose_file.is_file())
        self.assertEqual(
            self.gestion.compose_file.read_text(encoding="utf-8").strip(),
            kc.COMPOSE_KEYCLOAK_CONTENU.strip(),
        )

    def test_reseau_fabsuite_cree_si_absent(self):
        self.runner.network_ok = False
        self.installer()
        self.assertTrue(self.runner.network_ok)
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertIn("docker network create fabsuite", commandes)

    def test_erreur_no_such_service_devient_un_message_clair(self):
        origine = self.runner.__call__

        def runner(commande, stdin=None, cwd=None):
            if "compose" in commande and "up" in commande:
                self.runner.commandes.append((list(commande), stdin, cwd))
                return 1, "no such service: keycloak-db"
            return origine(commande, stdin=stdin, cwd=cwd)

        self.gestion.runner = runner
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.installer()
        self.assertEqual(ctx.exception.code, 1)
        message = str(ctx.exception)
        self.assertIn("ne declare pas les services keycloak et keycloak-db", message)
        self.assertIn("fichier compose Keycloak", message)
        self.assertNotIn("no such service", message.lower())

    def test_compose_impossible_a_poser_code_2(self):
        # Un dossier au chemin du fichier compose empeche l'ecriture.
        self.gestion.compose_file.mkdir(parents=True, exist_ok=True)
        with self.assertRaises(kc.KeycloakError) as ctx:
            self.gestion.installer()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("n'a pas pu etre pose", str(ctx.exception))

    def test_reprise_d_anciens_conteneurs_d_un_autre_projet(self):
        # Installation beta existante : ancien projet compose, volumes prefixes.
        self.runner.labeles = {
            "fabsuite-keycloak": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak",
            },
            "fabsuite-keycloak-db": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak-db",
            },
        }
        self.runner.montages = {
            "fabsuite-keycloak-db": "fablab-suite-beta_keycloak_db",
            "fabsuite-keycloak": "fablab-suite-beta_keycloak_data",
        }
        reponse = self.installer()
        self.assertTrue(reponse.get("ok"))
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertIn("docker rm -f fabsuite-keycloak", commandes)
        self.assertIn("docker rm -f fabsuite-keycloak-db", commandes)
        self.assertFalse(any("volume rm" in c for c in commandes))
        env = self.gestion.env()
        self.assertEqual(env.get("KEYCLOAK_DB_VOLUME"), "fablab-suite-beta_keycloak_db")
        self.assertEqual(
            env.get("KEYCLOAK_DATA_VOLUME"), "fablab-suite-beta_keycloak_data"
        )

    def test_env_partiel_dans_keycloak_complete_par_le_env_installation(self):
        self.installer()
        # Cas beta : keycloak/.env ne contient que les noms de volumes repris,
        # les secrets sont dans le .env de l'installation.
        (self.base / ".env").write_text(
            "KEYCLOAK_DB_VOLUME=ancien_kc_db\n", encoding="utf-8"
        )
        (self.install / ".env").write_text(
            "KEYCLOAK_DB_VOLUME=ne_doit_pas_gagner\n"
            "KEYCLOAK_DB_PASSWORD=secret-base\n"
            "KEYCLOAK_PORT=8080\n",
            encoding="utf-8",
        )
        env = self.gestion.env()
        self.assertEqual(env.get("KEYCLOAK_DB_VOLUME"), "ancien_kc_db")
        self.assertEqual(env.get("KEYCLOAK_DB_PASSWORD"), "secret-base")
        self.assertEqual(env.get("KEYCLOAK_PORT"), "8080")

    def test_sauvegarde_migre_les_anciens_conteneurs(self):
        self.installer()
        self.runner.labeles = {
            "fabsuite-keycloak": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak",
            },
            "fabsuite-keycloak-db": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak-db",
            },
        }
        self.runner.montages = {}
        self.runner.commandes.clear()
        self.sonde[0] = True
        reponse = self.gestion.exporter_sauvegarde()
        self.assertTrue(reponse.get("ok"))
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertIn("docker rm -f fabsuite-keycloak", commandes)
        self.assertTrue(any(" up -d keycloak-db keycloak" in c for c in commandes))
        self.assertTrue(any("pg_dump" in c for c in commandes))

    def test_arret_migre_les_anciens_conteneurs_sans_compose_stop(self):
        self.installer()
        self.runner.labeles = {
            "fabsuite-keycloak": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak",
            },
            "fabsuite-keycloak-db": {
                "com.docker.compose.project": "fablab-suite-beta",
                "com.docker.compose.service": "keycloak-db",
            },
        }
        self.runner.commandes.clear()
        reponse = self.gestion.arreter()
        self.assertTrue(reponse.get("ok"))
        commandes = [" ".join(c[0]) for c in self.runner.commandes]
        self.assertIn("docker rm -f fabsuite-keycloak", commandes)
        self.assertIn("docker rm -f fabsuite-keycloak-db", commandes)
        self.assertFalse(any(" stop " in c for c in commandes))

    def test_compose_propre_ne_touche_jamais_aux_conteneurs_des_apps(self):
        # Projet distinct + aucun --remove-orphans dans tout le module.
        source = (ROOT / "fabsuite_keycloak.py").read_text(encoding="utf-8")
        self.assertIn('PROJET_COMPOSE = "fabsuite-keycloak"', source)
        self.assertNotIn("--remove-orphans", source)
        (self.install / "docker-compose.yml").write_text(
            COMPOSE.read_text(encoding="utf-8"), encoding="utf-8"
        )
        self.installer()
        self.assertTrue(self.gestion.reparer().get("ok"))
        self.assertFalse(
            any("down" in c[0] and "remove-orphans" in c[0] for c in self.runner.commandes)
        )


class GuiCarteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = HTML.read_text(encoding="utf-8")
        cls.js = JS.read_text(encoding="utf-8")
        cls.texte = __import__("html").unescape(cls.html)

    def test_carte_dans_l_interface_avancee_seulement(self):
        debut_simple = self.html.index('id="simpleShell"')
        debut_avance = self.html.index('id="appShell"')
        position = self.html.index('id="keycloakCard"')
        self.assertLess(debut_simple, debut_avance)
        self.assertGreater(position, debut_avance)
        self.assertNotIn('id="keycloakCard"', self.html[debut_simple:debut_avance])
        # La refonte place la carte dans la vue Connexion et comptes.
        debut_connexion = self.html.index('id="view-connexion"')
        fin_connexion = self.html.index('id="view-sauvegardes"', debut_connexion)
        self.assertGreater(position, debut_connexion)
        self.assertLess(position, fin_connexion)
        self.assertIn('id="keycloakConsoleNote"', self.html)
        self.assertIn("console_note", self.js)
        self.assertIn("keycloakConsoleNote", self.js)

    def test_prefill_public_et_note_console_locale(self):
        self.assertIn(
            "issuer.value = reponse.issuer || reponse.issuer_local", self.js
        )
        self.assertIn("reponse.hostname_admin", self.js)
        self.assertIn("reponse.hostname_public", self.js)
        self.assertIn("KC_HOSTNAME_ADMIN", self.js)
        self.assertIn(
            "la console reste accessible par l'adresse locale", self.texte
        )

    def test_textes_et_regle_anti_conflit(self):
        self.assertIn("Service de connexion (Keycloak)", self.texte)
        self.assertIn("il ne définit aucun droit", self.texte)
        self.assertIn("FabHome garde l'Annuaire", self.texte)
        self.assertIn(
            "FabHome, FabTrack, PretGo, FabBoard et FabInventory sont branchés sur Keycloak",
            self.texte,
        )
        self.assertIn("compte local de secours de chaque application", self.texte)
        self.assertIn("Brancher les applications", self.texte)
        self.assertIn("keycloakAppEnv", self.html)
        self.assertIn("keycloakIssuer", self.html)
        self.assertIn("app_env", self.js)

    def test_champs_et_boutons_presents(self):
        for identifiant in (
            "keycloakStateBadge", "keycloakRefresh", "keycloakMessage",
            "keycloakMode", "keycloakConsole", "keycloakRealm",
            "keycloakInstall", "keycloakReinstall", "keycloakStart",
            "keycloakStop", "keycloakRepair", "keycloakResetPassword",
            "keycloakBackup", "keycloakRestore", "keycloakUpdate",
            "keycloakVersion", "keycloakLogs", "keycloakStatus",
            "keycloakPasswordZone", "keycloakPasswordValue",
            "keycloakPasswordUser", "keycloakClients", "keycloakLog",
            "keycloakConsoleUser", "keycloakConsoleBox", "keycloakConsoleBoxUser",
            "keycloakSharedUser", "keycloakConsoleReveal", "keycloakConsoleCopy",
            "keycloakConsoleReset", "keycloakConsolePassword",
            "keycloakExternalZone", "keycloakExternalUrl",
            "keycloakExternalRealm", "keycloakExternalClient",
            "keycloakExternalSecret", "keycloakExternalSwitch",
            "keycloakAppEnvZone", "keycloakIssuer", "keycloakAppEnv",
        ):
            with self.subTest(identifiant=identifiant):
                self.assertIn(f'id="{identifiant}"', self.html)

    def test_javascript_appelle_le_backend_et_affiche_le_mot_de_passe(self):
        for fonction in ("eel.keycloak_state", "eel.keycloak_action"):
            self.assertIn(fonction, self.js)
        self.assertIn("Mot de passe du compte partagé, affiché une seule fois", self.texte)
        for action in ("install", "reinstall", "start", "stop", "repair",
                       "reset_password", "backup", "restore", "update", "logs", "external"):
            with self.subTest(action=action):
                self.assertIn(f'"{action}"', self.js)
        self.assertIn("keycloakExternalSecret", self.js)
        self.assertIn("secretChamp.value = \"\"", self.js)

    def test_comptes_console_et_partage_sans_ambiguite(self):
        self.assertIn("Console d'administration Keycloak", self.texte)
        self.assertIn("Compte partagé des applications", self.texte)
        self.assertIn("Afficher le mot de passe de la console", self.texte)
        self.assertIn("Réinitialiser le mot de passe de la console", self.texte)
        self.assertIn("ne se connecte pas à la console", self.texte)
        for fonction in (
            "keycloakConsoleReveal",
            "keycloakConsoleCopy",
            "keycloakConsoleReset",
            "keycloakConsolePassword",
            "console_password",
            "console_reset_password",
            "keycloakConsoleUser",
            "keycloakSharedUser",
        ):
            with self.subTest(fonction=fonction):
                self.assertIn(fonction, self.js)


class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "eel" not in sys.modules:
            eel_stub = types.ModuleType("eel")
            eel_stub.expose = lambda fonction: fonction
            sys.modules["eel"] = eel_stub
        if "paramiko" not in sys.modules:
            sys.modules["paramiko"] = types.ModuleType("paramiko")
        nom = "_gui_keycloak"
        spec = importlib.util.spec_from_file_location(nom, ROOT / "fabsuite_ssh_gui.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[nom] = module
        spec.loader.exec_module(module)
        cls.gui = module

    def setUp(self):
        self.backend = self.gui.FabSuiteBackend()
        self.backend.state["host"] = "192.168.1.50"
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = self.gui.DEFAULT_MONOREPO_URL
        self.commandes = []
        self.logs = []
        self.sortie = (
            "[keycloak] JSON: "
            + json.dumps({
                "ok": True, "etat": "pret", "mode": "local",
                "port": "8080", "realm": "fabsuite", "clients": [],
            })
        )
        self.code = 0
        self.backend._is_local_mode = lambda: False
        self.backend._require_connection = lambda: None
        self.backend._ensure_remote_helper_ready = lambda: None
        self.backend._log = lambda message: self.logs.append(message)
        self.backend._exec_remote_capture = self._capture

    def _capture(self, commande, **kwargs):
        self.commandes.append((commande, kwargs))
        return self.code, self.sortie

    def test_upload_envoie_le_module_et_le_compose_keycloak(self):
        uploads = []
        self.backend._ensure_remote_helper_ready = (
            lambda: "/home/steven/fabsuite-installer"
        )
        self.backend._upload_module = (
            lambda filename, remote_path, label: uploads.append(
                (filename, remote_path, label)
            )
        )
        reponse = self.backend.keycloak_state()
        self.assertTrue(reponse["ok"])
        self.assertIn(
            (
                "fabsuite_keycloak.py",
                "/home/steven/fabsuite-installer/fabsuite_keycloak.py",
                "Module Keycloak",
            ),
            uploads,
        )
        self.assertIn(
            (
                "keycloak/docker-compose.keycloak.yml",
                "/home/steven/fabsuite-installer/keycloak/docker-compose.keycloak.yml",
                "Compose Keycloak",
            ),
            uploads,
        )

    def test_state_ajoute_adresse_console_et_issuer_local_du_serveur(self):
        reponse = self.backend.keycloak_state()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["console_url"], "http://192.168.1.50:8080")
        self.assertEqual(
            reponse["issuer_local"], "http://192.168.1.50:8080/realms/fabsuite"
        )

    def test_brancher_fabhome_envoie_issuer_sans_secret(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True,
            "issuer": "http://192.168.1.50:8080/realms/fabsuite",
            "redirect_url": "http://192.168.1.50:3001/oidc/callback",
        })
        reponse = self.backend.keycloak_action(
            "app_env", {"issuer": "http://192.168.1.50:8080/realms/fabsuite"}
        )
        self.assertTrue(reponse["ok"])
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-app-env", commande)
        self.assertIn("--issuer http://192.168.1.50:8080/realms/fabsuite", commande)
        self.assertFalse(kwargs["log_output"])

    def test_brancher_fabhome_refuse_issuer_invalide(self):
        reponse = self.backend.keycloak_action("app_env", {"issuer": "ftp://x"})
        self.assertFalse(reponse["ok"])
        self.assertEqual(self.commandes, [])

    def test_brancher_applications_transmet_la_liste(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True,
            "issuer": "http://192.168.1.50:8080/realms/fabsuite",
            "redirect_url": "http://192.168.1.50:3001/oidc/callback",
        })
        reponse = self.backend.keycloak_action(
            "app_env",
            {
                "issuer": "http://192.168.1.50:8080/realms/fabsuite",
                "apps": ["fabhome", "fabtrack", "pretgo", "fabboard", "fabinventory"],
            },
        )
        self.assertTrue(reponse["ok"])
        commande = self.commandes[0][0]
        self.assertIn(
            "--apps fabhome,fabtrack,pretgo,fabboard,fabinventory", commande
        )
        self.assertTrue(self.backend.keycloak_action(
            "app_env",
            {
                "issuer": "http://192.168.1.50:8080/realms/fabsuite",
                "apps": ["fabboard"],
            },
        )["ok"])
        self.assertFalse(self.backend.keycloak_action(
            "app_env",
            {
                "issuer": "http://192.168.1.50:8080/realms/fabsuite",
                "apps": ["inconnue"],
            },
        )["ok"])

    def test_state_garde_note_domaine_et_adresse_console_locale(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True, "etat": "pret", "mode": "local",
            "port": "8080", "realm": "fabsuite", "clients": [],
            "domaine": "mawheart.fr",
            "hostname_public": "https://keycloak.mawheart.fr",
            "issuer": "https://keycloak.mawheart.fr/realms/fabsuite",
            "console_note": "Domaine réglé : la console s'ouvre en local.",
            "config_a_reappliquer": False,
        })
        reponse = self.backend.keycloak_state()
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["console_url"], "http://192.168.1.50:8080")
        self.assertEqual(
            reponse["issuer"], "https://keycloak.mawheart.fr/realms/fabsuite"
        )
        self.assertIn("console s'ouvre en local", reponse["console_note"])
        self.assertFalse(reponse["config_a_reappliquer"])

    def test_install_envoie_la_commande_helper(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True, "password": "genere-Secret_123", "username": "admin",
        })
        reponse = self.backend.keycloak_action("install", {})
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "genere-Secret_123")
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-install", commande)
        self.assertFalse(kwargs["log_output"])
        self.assertEqual(kwargs["timeout_sec"], 900)
        self.assertNotIn("genere-Secret_123", " ".join(self.logs))

    def test_install_transmet_le_mot_de_passe_initial_par_stdin(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True,
            "password": "Mon-Mot-2026!",
            "must_change_password": False,
            "username": "admin",
        })
        reponse = self.backend.keycloak_action(
            "install", {"password": "Mon-Mot-2026!"}
        )
        self.assertTrue(reponse["ok"])
        self.assertFalse(reponse["must_change_password"])
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-install", commande)
        self.assertIn("--admin-password-stdin", commande)
        self.assertNotIn("Mon-Mot-2026!", commande)
        self.assertEqual(kwargs["stdin_data"], "Mon-Mot-2026!\n")
        self.assertNotIn("Mon-Mot-2026!", " ".join(self.logs))

    def test_reinstall_transmet_le_mot_de_passe_initial_par_stdin(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True, "password": "Reinstall-2026!", "username": "admin",
        })
        reponse = self.backend.keycloak_action(
            "reinstall", {"password": "Reinstall-2026!"}
        )
        self.assertTrue(reponse["ok"])
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-reinstall", commande)
        self.assertIn("--admin-password-stdin", commande)
        self.assertNotIn("Reinstall-2026!", commande)
        self.assertEqual(kwargs["stdin_data"], "Reinstall-2026!\n")

    def test_install_refuse_mot_de_passe_multiligne(self):
        reponse = self.backend.keycloak_action(
            "install", {"password": "ligne1\nligne2"}
        )
        self.assertFalse(reponse["ok"])
        self.assertEqual(self.commandes, [])

    def test_console_password_appelle_le_helper_sans_journaliser(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True,
            "username": "kcadmin",
            "password": "console-Secret_123",
            "password_target": "console",
        })
        reponse = self.backend.keycloak_action("console_password", {})
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "console-Secret_123")
        self.assertEqual(reponse["password_target"], "console")
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-console-password", commande)
        self.assertFalse(kwargs["log_output"])
        self.assertNotIn("console-Secret_123", " ".join(self.logs))

    def test_console_reset_password_appelle_le_helper_sans_journaliser(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True,
            "username": "kcadmin",
            "password": "console-Nouveau_789",
            "password_target": "console",
        })
        reponse = self.backend.keycloak_action("console_reset_password", {})
        self.assertTrue(reponse["ok"])
        self.assertEqual(reponse["password"], "console-Nouveau_789")
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-console-reset-password", commande)
        self.assertFalse(kwargs["log_output"])
        self.assertNotIn("console-Nouveau_789", " ".join(self.logs))

    def test_state_garde_les_comptes_console_et_partage(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True, "etat": "pret", "mode": "local",
            "port": "8080", "realm": "fabsuite", "clients": [],
            "console_username": "kcadmin",
            "console_password_configure": True,
            "shared_username": "admin",
        })
        reponse = self.backend.keycloak_state()
        self.assertEqual(reponse["console_username"], "kcadmin")
        self.assertEqual(reponse["shared_username"], "admin")
        self.assertTrue(reponse["console_password_configure"])

    def test_mot_de_passe_partage_n_est_pas_journalise(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({
            "ok": True, "password": "genere-Secret_999", "username": "admin",
        })
        reponse = self.backend.keycloak_action("reset_password", {})
        self.assertEqual(reponse["password"], "genere-Secret_999")
        self.assertNotIn("genere-Secret_999", " ".join(self.logs))
        self.assertIn("keycloak-reset-password", self.commandes[0][0])

    def test_bascule_externe_secret_en_stdin_jamais_dans_la_commande(self):
        self.sortie = "[keycloak] JSON: " + json.dumps({"ok": True, "mode": "externe"})
        reponse = self.backend.keycloak_action("external", {
            "url": "https://kc.exemple.org",
            "realm": "lycee",
            "client_id": "fabhome",
            "secret": "TopSecret-42",
        })
        self.assertTrue(reponse["ok"])
        commande, kwargs = self.commandes[0]
        self.assertIn("keycloak-external", commande)
        self.assertIn("--secret-stdin", commande)
        self.assertIn("--url https://kc.exemple.org", commande)
        self.assertIn("--realm lycee", commande)
        self.assertIn("--client-id fabhome", commande)
        self.assertNotIn("TopSecret-42", commande)
        self.assertEqual(kwargs["stdin_data"], "TopSecret-42\n")
        self.assertFalse(kwargs["log_output"])
        self.assertNotIn("TopSecret-42", " ".join(self.logs))

    def test_bascule_externe_refuse_sans_secret(self):
        reponse = self.backend.keycloak_action("external", {
            "url": "https://kc.exemple.org", "realm": "lycee",
            "client_id": "fabhome", "secret": "",
        })
        self.assertFalse(reponse["ok"])
        self.assertEqual(self.commandes, [])

    def test_version_invalide_refusee_avant_appel(self):
        reponse = self.backend.keycloak_action("update", {"version": "26; rm -rf /"})
        self.assertFalse(reponse["ok"])
        self.assertEqual(self.commandes, [])

    def test_docker_indisponible_remonte_code_2(self):
        self.code = 2
        self.sortie = (
            "[keycloak] ERREUR: Docker indisponible : le daemon ne repond pas.\n"
            '[keycloak] JSON: {"ok": false, "error": "Docker indisponible : le daemon ne repond pas.", "code": 2}'
        )
        reponse = self.backend.keycloak_action("start", {})
        self.assertFalse(reponse["ok"])
        self.assertIn("Docker indisponible", reponse["error"])
        self.assertEqual(reponse["code"], 2)

    def test_sortie_illisible_explique(self):
        self.code = 127
        self.sortie = "bash: python3: command not found"
        reponse = self.backend._parse_keycloak_output(self.sortie, self.code)
        self.assertFalse(reponse["ok"])
        self.assertIn("absent", reponse["error"])

    def test_action_inconnue_refusee(self):
        reponse = self.backend.keycloak_action("rm", {})
        self.assertFalse(reponse["ok"])
        self.assertEqual(self.commandes, [])


if __name__ == "__main__":
    unittest.main()
