"""Tests FabHome : lecture seule des comptes Keycloak (mode simulé et HTTP).

Aucun vrai Keycloak n'est demandé : le mode simulé et un faux client HTTP
couvrent la pagination, les refus, l'indisponibilité et l'absence de secret
dans les résultats ou messages.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import keycloak_comptes  # noqa: E402

ENV_KEYS = (
    "FABSUITE_KEYCLOAK_CONFIG",
    "FABSUITE_KEYCLOAK_DIR",
    "FABSUITE_KEYCLOAK_COMPTES_MODE",
    "FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON",
    "FABSUITE_KEYCLOAK_COMPTES_SIMULES_FICHIER",
    "FABSUITE_KEYCLOAK_COMPTES_CACHE_SECONDS",
    "FABSUITE_KEYCLOAK_TIMEOUT",
    "FABSUITE_OIDC_ISSUER",
    "FABSUITE_ADMIN_PARTAGE_USERNAME",
)


class KeycloakComptesTests(unittest.TestCase):
    def setUp(self):
        self._sauvegarde = {cle: os.environ.get(cle) for cle in ENV_KEYS}
        for cle in ENV_KEYS:
            os.environ.pop(cle, None)
        keycloak_comptes.reinitialiser_cache()
        self.addCleanup(self._restaurer)

    def _restaurer(self):
        for cle, valeur in self._sauvegarde.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur
        keycloak_comptes.reinitialiser_cache()

    def _config(self, dossier, contenu=None):
        chemin = os.path.join(dossier, "config.json")
        donnees = contenu or {
            "issuer": "http://keycloak.test:8080",
            "realm": "fabsuite",
            "console_admin": {
                "username": "service-test",
                "password": "secret-tres-prive",
            },
        }
        with open(chemin, "w", encoding="utf-8") as handle:
            json.dump(donnees, handle)
        os.environ["FABSUITE_KEYCLOAK_CONFIG"] = chemin
        return chemin

    def test_mode_simule_json_sans_reseau(self):
        os.environ["FABSUITE_KEYCLOAK_COMPTES_MODE"] = "simule"
        os.environ["FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON"] = json.dumps(
            [
                {"sub": "sub-b", "username": "bob", "email": "bob@example.org",
                 "firstName": "Bob", "lastName": "Fablab", "enabled": False},
                {"id": "sub-a", "username": "alice",
                 "email": "alice@example.org"},
                "carol",
            ]
        )
        with mock.patch.object(
            keycloak_comptes, "_requete_json",
            side_effect=AssertionError("aucun appel réseau en mode simulé"),
        ):
            resultat = keycloak_comptes.lire_comptes()

        self.assertEqual(resultat["etat"], "ok")
        self.assertTrue(resultat["modifiable"])
        self.assertEqual(resultat["source"], "simule")
        self.assertEqual(
            [c["username"] for c in resultat["comptes"]],
            ["alice", "bob", "carol"],
        )
        alice = resultat["comptes"][0]
        self.assertEqual(alice["sub"], "sub-a")
        self.assertTrue(alice["enabled"])
        bob = resultat["comptes"][1]
        self.assertEqual(bob["sub"], "sub-b")
        self.assertEqual(bob["nom"], "Bob Fablab")
        self.assertFalse(bob["enabled"])
        self.assertEqual(set(alice), {"sub", "username", "nom", "email", "enabled"})

    def test_admin_partage_lu_en_env_puis_dans_config_sans_valeur_en_dur(self):
        # Sans variable ni fichier : aucune valeur par défaut.
        os.environ["FABSUITE_KEYCLOAK_CONFIG"] = "/chemin/absent/config.json"
        self.assertEqual(keycloak_comptes.identifiant_admin_partage(), "")
        self.assertFalse(keycloak_comptes.est_admin_partage("admin"))

        # Repli sur shared_admin.username de keycloak/config.json.
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            self._config(tmp, {
                "issuer": "http://keycloak.test:8080",
                "realm": "fabsuite",
                "shared_admin": {"username": "compte-service-test"},
            })
            self.assertEqual(
                keycloak_comptes.identifiant_admin_partage(),
                "compte-service-test",
            )
            self.assertTrue(
                keycloak_comptes.est_admin_partage("Compte-Service-Test")
            )
            self.assertFalse(keycloak_comptes.est_admin_partage("autre"))

            # La variable d'environnement a priorité sur le fichier.
            os.environ["FABSUITE_ADMIN_PARTAGE_USERNAME"] = "autre-service"
            self.assertEqual(
                keycloak_comptes.identifiant_admin_partage(),
                "autre-service",
            )
            self.assertFalse(
                keycloak_comptes.est_admin_partage("compte-service-test")
            )

    def test_session_admin_partage_utilise_le_meme_controle_de_configuration(self):
        # Sans configuration : aucun nom en dur, même « admin » n'est pas reconnu.
        os.environ["FABSUITE_KEYCLOAK_CONFIG"] = "/chemin/absent/config.json"
        self.assertFalse(keycloak_comptes.est_admin_partage_session(
            {"oidc_username": "admin"}))
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            self._config(tmp, {
                "issuer": "http://keycloak.test:8080",
                "realm": "fabsuite",
                "shared_admin": {"username": "compte-service-test"},
            })
            self.assertTrue(keycloak_comptes.est_admin_partage_session(
                {"oidc_username": " Compte-Service-Test "}))
            # Le nom d'affichage (admin_username) n'est jamais utilisé.
            self.assertFalse(keycloak_comptes.est_admin_partage_session(
                {"admin_username": "compte-service-test"}))
            self.assertFalse(keycloak_comptes.est_admin_partage_session(
                {"oidc_username": "alice",
                 "admin_username": "compte-service-test"}))
            self.assertFalse(keycloak_comptes.est_admin_partage_session({}))
            os.environ["FABSUITE_ADMIN_PARTAGE_USERNAME"] = "autre-service"
            self.assertFalse(keycloak_comptes.est_admin_partage_session(
                {"oidc_username": "compte-service-test"}))
            self.assertTrue(keycloak_comptes.est_admin_partage_session(
                {"oidc_username": "autre-service"}))

    def test_mode_simule_fichier(self):
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-sim-") as tmp:
            chemin = os.path.join(tmp, "comptes.json")
            with open(chemin, "w", encoding="utf-8") as handle:
                json.dump([{"sub": "f-1", "username": "fichier"}], handle)
            os.environ["FABSUITE_KEYCLOAK_COMPTES_MODE"] = "simule"
            os.environ["FABSUITE_KEYCLOAK_COMPTES_SIMULES_FICHIER"] = chemin
            resultat = keycloak_comptes.lire_comptes()
        self.assertEqual(resultat["etat"], "ok")
        self.assertEqual(
            [(c["sub"], c["username"]) for c in resultat["comptes"]],
            [("f-1", "fichier")],
        )

    def test_url_console_depuis_issuer_configure_et_env_public(self):
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            chemin = self._config(tmp, {
                "issuer": "http://192.168.1.65:8080/realms/fabsuite",
                "realm": "fabsuite",
            })
            self.assertEqual(
                keycloak_comptes.url_console(), "http://192.168.1.65:8080"
            )
            # L'issuer actif de l'application est suivi en priorité.
            os.environ["FABSUITE_OIDC_ISSUER"] = (
                "https://keycloak.lycee.example/realms/fabsuite"
            )
            self.assertEqual(
                keycloak_comptes.url_console(), "https://keycloak.lycee.example"
            )
            os.environ.pop("FABSUITE_OIDC_ISSUER", None)
            os.environ["FABSUITE_KEYCLOAK_CONFIG"] = chemin
            with open(chemin, "w", encoding="utf-8") as handle:
                json.dump({"realm": "fabsuite"}, handle)
            self.assertEqual(keycloak_comptes.url_console(), "")

    def test_http_pagination_lecture_seule_et_sans_secret(self):
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            self._config(tmp)
            appels = []

            def faux_http(method, url, *, data=None, headers=None, timeout=3.0):
                appels.append((method, url, data, dict(headers or {})))
                if method == "POST" and url.endswith(
                    "/realms/master/protocol/openid-connect/token"
                ):
                    self.assertIn("grant_type=password", data)
                    self.assertIn("client_id=admin-cli", data)
                    return 200, {"access_token": "jeton-test-prive"}
                if method == "GET" and "/admin/realms/fabsuite/users?" in url:
                    self.assertEqual(
                        headers.get("Authorization"), "Bearer jeton-test-prive"
                    )
                    if "first=0&" in url:
                        return 200, [{
                            "id": "sub-1", "username": "alice",
                            "firstName": "Alice", "lastName": "Fablab",
                            "email": "alice@example.org", "enabled": True,
                        }]
                    if "first=1&" in url:
                        return 200, [{
                            "id": "sub-2", "username": "bob",
                            "email": "bob@example.org", "enabled": False,
                        }]
                    return 200, []
                raise AssertionError(f"appel inattendu : {method} {url}")

            with mock.patch.object(
                keycloak_comptes, "MAX_PAR_PAGE", 1
            ), mock.patch.object(
                keycloak_comptes, "_requete_json", side_effect=faux_http
            ):
                resultat = keycloak_comptes.lire_comptes(force=True)

        self.assertEqual(resultat["etat"], "ok")
        self.assertEqual(resultat["source"], "keycloak")
        self.assertEqual(
            [(c["sub"], c["username"]) for c in resultat["comptes"]],
            [("sub-1", "alice"), ("sub-2", "bob")],
        )
        self.assertEqual(
            [appel[0] for appel in appels], ["POST", "GET", "GET", "GET"]
        )
        # Seule la demande de jeton est un POST ; aucune écriture de compte.
        for method, url, _data, _headers in appels[1:]:
            self.assertEqual(method, "GET")
            self.assertIn("/admin/realms/fabsuite/users", url)
        texte = json.dumps(resultat, ensure_ascii=False)
        self.assertNotIn("secret-tres-prive", texte)
        self.assertNotIn("jeton-test-prive", texte)

    def test_refus_http_ne_propage_aucun_secret(self):
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            self._config(tmp)

            def refuse(method, url, *, data=None, headers=None, timeout=3.0):
                return 401, {"error_description": "secret-tres-prive"}

            with mock.patch.object(
                keycloak_comptes, "_requete_json", side_effect=refuse
            ):
                resultat = keycloak_comptes.lire_comptes(force=True)
        self.assertEqual(resultat["etat"], "indisponible")
        self.assertFalse(resultat["modifiable"])
        self.assertEqual(resultat["comptes"], [])
        self.assertIn("HTTP 401", resultat["message"])
        self.assertNotIn("secret-tres-prive", json.dumps(resultat, ensure_ascii=False))

    def test_keycloak_injoignable_etat_lisible(self):
        with tempfile.TemporaryDirectory(prefix="fabhome-kc-") as tmp:
            self._config(tmp)
            with mock.patch.object(
                keycloak_comptes, "_requete_json",
                side_effect=OSError("connexion refusée"),
            ):
                resultat = keycloak_comptes.lire_comptes(force=True)
        self.assertEqual(resultat["etat"], "indisponible")
        self.assertFalse(resultat["modifiable"])
        self.assertIn("Keycloak ne répond pas", resultat["message"])
        self.assertNotIn("secret-tres-prive", json.dumps(resultat, ensure_ascii=False))

    def test_configuration_absente_sans_appel(self):
        os.environ["FABSUITE_KEYCLOAK_CONFIG"] = "/chemin/absent/config.json"
        with mock.patch.object(
            keycloak_comptes, "_requete_json",
            side_effect=AssertionError("aucun appel sans configuration"),
        ):
            resultat = keycloak_comptes.lire_comptes(force=True)
        self.assertEqual(resultat["etat"], "indisponible")
        self.assertFalse(resultat["modifiable"])
        self.assertIn("n'est pas configuré", resultat["message"])

    def test_cache_court_respecte_et_reinitialisable(self):
        os.environ["FABSUITE_KEYCLOAK_COMPTES_MODE"] = "simule"
        os.environ["FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON"] = json.dumps(
            [{"sub": "s-1", "username": "test"}]
        )
        with mock.patch.object(
            keycloak_comptes, "_lire", wraps=keycloak_comptes._lire
        ) as lire:
            premier = keycloak_comptes.lire_comptes()
            second = keycloak_comptes.lire_comptes()
            self.assertEqual(lire.call_count, 1)
            keycloak_comptes.reinitialiser_cache()
            troisieme = keycloak_comptes.lire_comptes()
            self.assertEqual(lire.call_count, 2)
        self.assertEqual(premier, second)
        self.assertEqual(second, troisieme)
        # La copie renvoyée n'altère pas le cache.
        premier["comptes"].clear()
        self.assertEqual(len(keycloak_comptes.lire_comptes()["comptes"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
