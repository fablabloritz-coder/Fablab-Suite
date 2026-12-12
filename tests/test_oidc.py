"""Tests unitaires du socle OIDC partagé (`fabsuite_core.oidc`).

Aucune connexion réelle : le transport HTTP est simulé et l'ID token est signé
avec une clé RSA de test jetable, générée uniquement pour ces tests. Elle ne
protège aucun secret réel et n'est utilisée par aucune application.

    python3 -m unittest tests.test_oidc -v
"""

import base64
import hashlib
import importlib.util
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "FabHome" / "fabsuite_core" / "oidc.py"

_spec = importlib.util.spec_from_file_location("_fabsuite_oidc_tests", MODULE_PATH)
oidc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = oidc
_spec.loader.exec_module(oidc)
REQUETE_JSON_ORIGINELLE = oidc._requete_json

ISSUER = "https://authdesk.example/realms/fabdesk"
CLIENT_ID = "fabsuite"
REDIRECT_URL = "https://fabhome.example/oidc/callback"
ADMIN_GROUP = "fablab-admins"

DECOUVERTE = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/protocol/openid-connect/auth",
    "token_endpoint": f"{ISSUER}/protocol/openid-connect/token",
    "jwks_uri": f"{ISSUER}/protocol/openid-connect/certs",
    "end_session_endpoint": f"{ISSUER}/protocol/openid-connect/logout",
}

# Clé RSA de test jetable (2048 bits), utilisée seulement pour signer les
# jetons fabriqués par ces tests.
N = (
    "wFgC6STCfbeOom4iKBObYiTrrivhYg1EZGrY_t3A2wAGpeAsW68dMIryTvQdCZgP0sf7G6qF1xYjr-"
    "O61dd8bEibS69UDYmGGG6Ocu2qzXXqdvNmVOLgKlDIGe0Xgk_7OnvT1G_uF4ofZxskTGQayZut2eE"
    "6rzpcOw0PPCV6rJXs2bXBLD_tQmm6xvZFJTAxrVfqHyxOiNKDxFWEBp0QK0XiUBH8uR3R9Xcf539VZH"
    "_rbIh6WICJj3f2xO-hN9NgipHZOS5_JVfkCC4xtyT_b-Zm5D9cENX9XrDeUr1dkoty3-T0p_f37dVib"
    "bKy_bWGTwpNk0VM9ia2ZvwVMACPZw"
)
D = (
    "AnpGJ1MS5X2s0UjSTDcPpFcBAv0lUEo6QrTho-U4kiZqiRtD8JzNdA4GJKA3-e_cgrf5Jkt71Kz"
    "Zu6IXJDpvXt6C9mZrko6rJiHRpSDzBBlSjA-2L_FWnXtTtVaWTyM3adk-5EvaaRedY4prXRSMOv0A_"
    "OW0bmqcPFWxuyU2DFN1KHcrSTE4LHp7RA86vpZnwYHyShOlD1v5WGA8T8HMKiem6KRqLCmr4NOLIzNzp"
    "dvquudBEXEM3o4G7smSMxCVSEbnfWnt72u3BN3CiZTd36UrGqimW_9KI2DtSLFu4dUFBG1dXmHwfChrgb"
    "ZJcKwn7cyLBSY4Y78DDImNWCnaOQ"
)
E = 65537
TAILLE_CLE = 256
PREFIXE_DIGEST_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def _b64url(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).decode("ascii").rstrip("=")


def _entier(valeur: str) -> int:
    return int.from_bytes(base64.urlsafe_b64decode(valeur + "=" * (-len(valeur) % 4)), "big")


MODULUS = _entier(N)
EXPONENT_PRIVE = _entier(D)


def _jwks(*kids, modulus=N):
    return {
        "keys": [
            {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid, "n": modulus, "e": "AQAB"}
            for kid in kids
        ]
    }


def signer(revendications, kid="cle-test", algorithme="RS256"):
    """Fabrique un JWT RS256 signé avec la clé de test."""
    entete = {"alg": algorithme, "typ": "JWT", "kid": kid}
    entete_b64 = _b64url(json.dumps(entete).encode("utf-8"))
    charge_b64 = _b64url(json.dumps(revendications).encode("utf-8"))
    entree = f"{entete_b64}.{charge_b64}"
    if algorithme != "RS256":
        return f"{entree}."

    digest = hashlib.sha256(entree.encode("ascii")).digest()
    rembourrage = TAILLE_CLE - len(PREFIXE_DIGEST_SHA256) - len(digest) - 3
    encode = (
        b"\x00\x01"
        + b"\xff" * rembourrage
        + b"\x00"
        + PREFIXE_DIGEST_SHA256
        + digest
    )
    signature = pow(int.from_bytes(encode, "big"), EXPONENT_PRIVE, MODULUS)
    return f"{entree}.{_b64url(signature.to_bytes(TAILLE_CLE, 'big'))}"


def revendications(**surcharges):
    base = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "utilisateur-1",
        "exp": int(time.time()) + 300,
        "iat": int(time.time()),
        "name": "Alice Fablab",
        "email": "alice@example.org",
        "groups": ["fablab-admins", "fablab-membres"],
    }
    base.update(surcharges)
    return base


def config(**surcharges):
    valeurs = {
        "issuer": ISSUER,
        "client_id": CLIENT_ID,
        "client_secret": "secret-de-test",
        "redirect_url": REDIRECT_URL,
        "admin_group": ADMIN_GROUP,
        "enabled": True,
    }
    valeurs.update(surcharges)
    return oidc.OidcConfig(**valeurs)


ENV_COMPLET = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": ISSUER + "/",
    "FABSUITE_OIDC_CLIENT_ID": CLIENT_ID,
    "FABSUITE_OIDC_CLIENT_SECRET": "secret-de-test",
    "FABSUITE_OIDC_REDIRECT_URL": REDIRECT_URL,
    "FABSUITE_OIDC_ADMIN_GROUP": ADMIN_GROUP,
}


class FauxFournisseur:
    """Transport simulé : découverte, JWKS et jeton pilotables par test."""

    def __init__(self):
        self.appels = []
        self.decouverte = dict(DECOUVERTE)
        self.decouverte_disponible = True
        self.jwks = _jwks("cle-test")
        self.jwks_disponible = True
        self.jetons = (
            200,
            {
                "access_token": "acces-simule",
                "refresh_token": "rafraichissement-simule",
                "id_token": "id-token-simule",
                "token_type": "Bearer",
                "expires_in": 300,
            },
        )
        self.jwks_recharges = []

    def __call__(self, methode, url, donnees=None, timeout=None):
        self.appels.append(
            {"methode": methode, "url": url, "donnees": donnees, "timeout": timeout}
        )
        if url.endswith("/.well-known/openid-configuration"):
            if not self.decouverte_disponible:
                return None, None
            return 200, dict(self.decouverte)
        if url.endswith("/protocol/openid-connect/certs"):
            if not self.jwks_disponible:
                return None, None
            if self.jwks_recharges:
                return 200, self.jwks_recharges.pop(0)
            return 200, self.jwks
        if url.endswith("/protocol/openid-connect/token"):
            return self.jetons
        return None, None

    def urls(self, suffixe):
        return [appel["url"] for appel in self.appels if appel["url"].endswith(suffixe)]


class BaseOidcTest(unittest.TestCase):
    def setUp(self):
        oidc.reinitialiser_caches()
        self.fournisseur = FauxFournisseur()
        patcher = mock.patch.object(oidc, "_requete_json", side_effect=self.fournisseur)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hote_injoignable(self):
        return mock.patch.object(oidc, "_requete_json", return_value=(None, None))


class ConfigurationTests(unittest.TestCase):
    def test_desactive_sans_variable(self):
        self.assertIsNone(oidc.configuration_depuis_env({}))

    def test_desactive_par_zero(self):
        env = dict(ENV_COMPLET, FABSUITE_OIDC_ENABLED="0")
        self.assertIsNone(oidc.configuration_depuis_env(env))

    def test_valeurs_d_activation_acceptees(self):
        for valeur in ("1", "true", "TRUE", "yes", "on"):
            with self.subTest(valeur=valeur):
                env = dict(ENV_COMPLET, FABSUITE_OIDC_ENABLED=valeur)
                self.assertIsNotNone(oidc.configuration_depuis_env(env))

    def test_configuration_incomplete(self):
        for variable in (
            "FABSUITE_OIDC_ISSUER",
            "FABSUITE_OIDC_CLIENT_ID",
            "FABSUITE_OIDC_REDIRECT_URL",
        ):
            with self.subTest(variable=variable):
                env = dict(ENV_COMPLET)
                env.pop(variable)
                self.assertIsNone(oidc.configuration_depuis_env(env))

    def test_url_invalide_refusee(self):
        env = dict(ENV_COMPLET, FABSUITE_OIDC_REDIRECT_URL="ftp://exemple/callback")
        self.assertIsNone(oidc.configuration_depuis_env(env))
        env = dict(ENV_COMPLET, FABSUITE_OIDC_ISSUER="pas-une-url")
        self.assertIsNone(oidc.configuration_depuis_env(env))

    def test_champs_lus_et_issuer_normalise(self):
        cfg = oidc.configuration_depuis_env(ENV_COMPLET)

        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.issuer, ISSUER)
        self.assertEqual(cfg.client_id, CLIENT_ID)
        self.assertEqual(cfg.client_secret, "secret-de-test")
        self.assertEqual(cfg.redirect_url, REDIRECT_URL)
        self.assertEqual(cfg.admin_group, ADMIN_GROUP)
        self.assertTrue(cfg.enabled)

    def test_secret_facultatif_pour_client_public(self):
        env = dict(ENV_COMPLET)
        env.pop("FABSUITE_OIDC_CLIENT_SECRET")
        cfg = oidc.configuration_depuis_env(env)
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.client_secret, "")

    def test_groupe_admin_facultatif(self):
        env = dict(ENV_COMPLET)
        env.pop("FABSUITE_OIDC_ADMIN_GROUP")
        cfg = oidc.configuration_depuis_env(env)
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.admin_group, "")


class InertieTests(unittest.TestCase):
    """Sans configuration active : None partout, zéro requête réseau."""

    def test_aucune_requete_quand_desactive(self):
        with mock.patch.object(
            oidc, "_requete_json", side_effect=AssertionError("requête réseau interdite")
        ):
            self.assertIsNone(oidc.configuration_fournisseur(None))
            self.assertIsNone(oidc.url_autorisation(None, "state", "defi"))
            self.assertIsNone(oidc.url_deconnexion(None))
            self.assertIsNone(oidc.echanger_code(None, "code", "verifier"))
            self.assertIsNone(oidc.verifier_id_token(None, "a.b.c"))
            self.assertIsNone(oidc.identite_depuis_revendications({"sub": "x"}, None))

    def test_config_desactivee_traitee_comme_absente(self):
        cfg = config(enabled=False)
        with mock.patch.object(
            oidc, "_requete_json", side_effect=AssertionError("requête réseau interdite")
        ):
            self.assertIsNone(oidc.configuration_fournisseur(cfg))
            self.assertIsNone(oidc.url_autorisation(cfg, "state", "defi"))
            self.assertIsNone(oidc.url_deconnexion(cfg))
            self.assertIsNone(oidc.echanger_code(cfg, "code", "verifier"))
            self.assertIsNone(oidc.verifier_id_token(cfg, "a.b.c"))
            self.assertIsNone(oidc.identite_depuis_revendications({"sub": "x"}, cfg))

    def test_import_sans_effet_de_bord_reseau(self):
        oidc.reinitialiser_caches()
        self.assertEqual(oidc._CACHE_DECOUVERTE, {})
        self.assertEqual(oidc._CACHE_JWKS, {})


class UrlEtPkceTests(BaseOidcTest):
    def test_url_autorisation_utilise_la_decouverte(self):
        from urllib.parse import parse_qs, urlsplit

        url = oidc.url_autorisation(config(), "etat-123", "defi-abc")

        self.assertIsNotNone(url)
        parties = urlsplit(url)
        self.assertEqual(f"{parties.scheme}://{parties.netloc}{parties.path}", DECOUVERTE["authorization_endpoint"])
        parametres = parse_qs(parties.query)
        self.assertEqual(parametres["response_type"], ["code"])
        self.assertEqual(parametres["client_id"], [CLIENT_ID])
        self.assertEqual(parametres["redirect_uri"], [REDIRECT_URL])
        self.assertEqual(parametres["state"], ["etat-123"])
        self.assertEqual(parametres["code_challenge"], ["defi-abc"])
        self.assertEqual(parametres["code_challenge_method"], ["S256"])
        self.assertIn("openid", parametres["scope"][0])

    def test_url_autorisation_repli_keycloak_si_indisponible(self):
        with self.hote_injoignable():
            url = oidc.url_autorisation(config(), "etat", "defi")

        self.assertTrue(url.startswith(f"{ISSUER}/protocol/openid-connect/auth?"))
        self.assertIn("code_challenge_method=S256", url)

    def test_url_autorisation_refuse_state_ou_defi_vide(self):
        self.assertIsNone(oidc.url_autorisation(config(), "", "defi"))
        self.assertIsNone(oidc.url_autorisation(config(), "etat", ""))
        self.assertEqual(self.fournisseur.appels, [])

    def test_url_deconnexion(self):
        from urllib.parse import parse_qs, urlsplit

        url = oidc.url_deconnexion(config())
        self.assertIsNotNone(url)
        parties = urlsplit(url)
        self.assertEqual(f"{parties.scheme}://{parties.netloc}{parties.path}", DECOUVERTE["end_session_endpoint"])
        self.assertEqual(parse_qs(parties.query)["client_id"], [CLIENT_ID])
        self.assertNotIn("id_token_hint", parse_qs(parties.query))

        url = oidc.url_deconnexion(config(), id_token_hint="jeton", post_logout_redirect_uri=REDIRECT_URL)
        parametres = parse_qs(urlsplit(url).query)
        self.assertEqual(parametres["id_token_hint"], ["jeton"])
        self.assertEqual(parametres["post_logout_redirect_uri"], [REDIRECT_URL])

    def test_defi_pkce_s256(self):
        verifier = "verifier-de-test-0123456789"
        attendu = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
        self.assertEqual(oidc.defi_pkce(verifier), attendu)
        self.assertIsNone(oidc.defi_pkce(""))

    def test_creer_pkce(self):
        verifier, defi = oidc.creer_pkce()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        self.assertEqual(defi, oidc.defi_pkce(verifier))

    def test_decouverte_mise_en_cache(self):
        oidc.url_autorisation(config(), "etat", "defi")
        oidc.url_autorisation(config(), "etat", "defi")

        self.assertEqual(len(self.fournisseur.urls("/.well-known/openid-configuration")), 1)

    def test_echec_de_decouverte_mis_en_cache(self):
        self.fournisseur.decouverte_disponible = False

        self.assertIsNone(oidc.configuration_fournisseur(config()))
        self.assertIsNone(oidc.configuration_fournisseur(config()))

        self.assertEqual(len(self.fournisseur.urls("/.well-known/openid-configuration")), 1)

    def test_decouverte_expiree_rechargee(self):
        instant = oidc._horloge()
        oidc.configuration_fournisseur(config())
        with mock.patch.object(
            oidc, "_horloge", return_value=instant + oidc.DUREE_CACHE_DECOUVERTE + 1
        ):
            oidc.configuration_fournisseur(config())

        self.assertEqual(len(self.fournisseur.urls("/.well-known/openid-configuration")), 2)

    def test_decouverte_emetteur_incoherent_ignoree(self):
        self.fournisseur.decouverte = dict(DECOUVERTE, issuer="https://autre.example/realms/x")
        self.assertIsNone(oidc.configuration_fournisseur(config()))


class EchangeCodeTests(BaseOidcTest):
    def test_echange_envoie_les_parametres(self):
        jetons = oidc.echanger_code(config(), "code-autorisation", "verifier-pkce")

        self.assertIsInstance(jetons, oidc.Jetons)
        self.assertEqual(jetons.access_token, "acces-simule")
        self.assertEqual(jetons.refresh_token, "rafraichissement-simule")
        self.assertEqual(jetons.id_token, "id-token-simule")
        self.assertEqual(jetons.type_jeton, "Bearer")
        self.assertEqual(jetons.expire_dans, 300)

        requetes = [a for a in self.fournisseur.appels if a["url"].endswith("/protocol/openid-connect/token")]
        self.assertEqual(len(requetes), 1)
        requete = requetes[0]
        self.assertEqual(requete["methode"], "POST")
        self.assertEqual(requete["donnees"]["grant_type"], "authorization_code")
        self.assertEqual(requete["donnees"]["code"], "code-autorisation")
        self.assertEqual(requete["donnees"]["code_verifier"], "verifier-pkce")
        self.assertEqual(requete["donnees"]["redirect_uri"], REDIRECT_URL)
        self.assertEqual(requete["donnees"]["client_id"], CLIENT_ID)
        self.assertEqual(requete["donnees"]["client_secret"], "secret-de-test")
        self.assertLessEqual(requete["timeout"], 5)

    def test_echange_sans_secret(self):
        jetons = oidc.echanger_code(config(client_secret=""), "code", "verifier")

        self.assertIsNotNone(jetons)
        requete = [a for a in self.fournisseur.appels if a["url"].endswith("/token")][-1]
        self.assertNotIn("client_secret", requete["donnees"])

    def test_echange_http_erreur_renvoie_none(self):
        self.fournisseur.jetons = (400, {"error": "invalid_grant"})

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.echanger_code(config(), "code", "verifier"))

        self.assertIn("HTTP 400", "\n".join(journaux.output))

    def test_echange_fournisseur_injoignable(self):
        with self.hote_injoignable():
            with self.assertLogs("fabsuite_core.oidc", level="WARNING"):
                self.assertIsNone(oidc.echanger_code(config(), "code", "verifier"))

    def test_echange_reponse_incomplete(self):
        self.fournisseur.jetons = (200, {"access_token": "seulement-acces"})
        self.assertIsNone(oidc.echanger_code(config(), "code", "verifier"))

    def test_echange_code_ou_verifier_vide(self):
        self.assertIsNone(oidc.echanger_code(config(), "", "verifier"))
        self.assertIsNone(oidc.echanger_code(config(), "code", ""))
        self.assertEqual(self.fournisseur.appels, [])


class VerificationIdTokenTests(BaseOidcTest):
    def test_jeton_valide(self):
        jeton = signer(revendications())

        revendications_verifiees = oidc.verifier_id_token(config(), jeton)

        self.assertIsNotNone(revendications_verifiees)
        self.assertEqual(revendications_verifiees["sub"], "utilisateur-1")
        self.assertEqual(revendications_verifiees["iss"], ISSUER)

    def test_signature_invalide_payload_altere(self):
        jeton = signer(revendications())
        entete, _, signature = jeton.split(".")
        autre_charge = _b64url(json.dumps(revendications(sub="intrus")).encode("utf-8"))
        altere = f"{entete}.{autre_charge}.{signature}"

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.verifier_id_token(config(), altere))

        self.assertIn("signature invalide", "\n".join(journaux.output))

    def test_signature_invalide_aleatoire(self):
        entete, charge, _ = signer(revendications()).split(".")
        self.assertIsNone(oidc.verifier_id_token(config(), f"{entete}.{charge}.{_b64url(bytes(256))}"))

    def test_kid_inconnu_refuse(self):
        jeton = signer(revendications(), kid="cle-inconnue")
        self.fournisseur.jwks = _jwks("cle-test")

        self.assertIsNone(oidc.verifier_id_token(config(), jeton))

    def test_mauvais_aud(self):
        jeton = signer(revendications(aud="autre-client"))

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.verifier_id_token(config(), jeton))

        self.assertIn("audience", "\n".join(journaux.output))

    def test_audience_en_liste_acceptee(self):
        jeton = signer(revendications(aud=[CLIENT_ID, "account"]))
        self.assertIsNotNone(oidc.verifier_id_token(config(), jeton))

    def test_jeton_expire(self):
        jeton = signer(revendications(exp=int(time.time()) - oidc.TOLERANCE_HORLOGE - 10))

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.verifier_id_token(config(), jeton))

        self.assertIn("expiré", "\n".join(journaux.output))

    def test_tolerance_horloge_sur_exp(self):
        jeton = signer(revendications(exp=int(time.time()) - 30))
        self.assertIsNotNone(oidc.verifier_id_token(config(), jeton))

    def test_exp_absente(self):
        charge = revendications()
        charge.pop("exp")
        self.assertIsNone(oidc.verifier_id_token(config(), signer(charge)))

    def test_mauvais_issuer(self):
        jeton = signer(revendications(iss="https://autre.example/realms/x"))

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.verifier_id_token(config(), jeton))

        self.assertIn("émetteur", "\n".join(journaux.output))

    def test_algorithme_non_accepte(self):
        jeton = signer(revendications(), algorithme="none")

        with self.assertLogs("fabsuite_core.oidc", level="WARNING") as journaux:
            self.assertIsNone(oidc.verifier_id_token(config(), jeton))

        self.assertIn("algorithme", "\n".join(journaux.output))

    def test_format_invalide(self):
        for jeton in ("", "a.b", "a.b.c.d", "!!!.@@@.###", "e30.e30.AAAA+AAA"):
            with self.subTest(jeton=jeton):
                self.assertIsNone(oidc.verifier_id_token(config(), jeton))

    def test_jwks_mal_forme_ne_leve_pas(self):
        self.fournisseur.jwks = {"keys": None}

        with self.assertLogs("fabsuite_core.oidc", level="WARNING"):
            self.assertIsNone(oidc.verifier_id_token(config(), signer(revendications())))

    def test_jwks_mis_en_cache(self):
        jeton = signer(revendications())
        oidc.verifier_id_token(config(), jeton)
        oidc.verifier_id_token(config(), jeton)

        self.assertEqual(len(self.fournisseur.urls("/protocol/openid-connect/certs")), 1)

    def test_rotation_de_cle_par_kid(self):
        self.fournisseur.jwks_recharges = [_jwks("ancienne-cle"), _jwks("cle-test")]
        jeton = signer(revendications(), kid="cle-test")

        revendications_verifiees = oidc.verifier_id_token(config(), jeton)

        self.assertIsNotNone(revendications_verifiees)
        self.assertEqual(len(self.fournisseur.urls("/protocol/openid-connect/certs")), 2)

    def test_jwks_indisponible(self):
        self.fournisseur.jwks_disponible = False
        jeton = signer(revendications())

        with self.assertLogs("fabsuite_core.oidc", level="WARNING"):
            self.assertIsNone(oidc.verifier_id_token(config(), jeton))

    def test_claims_renvoyees_sont_une_copie(self):
        jeton = signer(revendications())
        claims = oidc.verifier_id_token(config(), jeton)
        claims["sub"] = "modifie"

        self.assertEqual(oidc.verifier_id_token(config(), jeton)["sub"], "utilisateur-1")


class IdentiteTests(unittest.TestCase):
    def test_admin_present(self):
        identite = oidc.identite_depuis_revendications(
            revendications(groups=["fablab-membres", ADMIN_GROUP]), config()
        )

        self.assertEqual(identite["sub"], "utilisateur-1")
        self.assertEqual(identite["nom"], "Alice Fablab")
        self.assertEqual(identite["email"], "alice@example.org")
        self.assertEqual(identite["groupes"], ["fablab-membres", ADMIN_GROUP])
        self.assertTrue(identite["est_admin"])

    def test_admin_absent(self):
        identite = oidc.identite_depuis_revendications(
            revendications(groups=["fablab-membres"]), config()
        )

        self.assertFalse(identite["est_admin"])

    def test_groupe_admin_non_configure(self):
        identite = oidc.identite_depuis_revendications(
            revendications(groups=[ADMIN_GROUP]), config(admin_group="")
        )

        self.assertFalse(identite["est_admin"])

    def test_groupe_isole_accepte(self):
        identite = oidc.identite_depuis_revendications(
            revendications(groups=ADMIN_GROUP), config()
        )

        self.assertEqual(identite["groupes"], [ADMIN_GROUP])
        self.assertTrue(identite["est_admin"])

    def test_nom_de_repli(self):
        charge = revendications()
        charge.pop("name")
        charge["preferred_username"] = "afablab"
        identite = oidc.identite_depuis_revendications(charge, config())
        self.assertEqual(identite["nom"], "afablab")

    def test_sub_absent(self):
        charge = revendications()
        charge.pop("sub")
        self.assertIsNone(oidc.identite_depuis_revendications(charge, config()))

    def test_claims_invalides(self):
        self.assertIsNone(oidc.identite_depuis_revendications(None, config()))
        self.assertIsNone(oidc.identite_depuis_revendications("texte", config()))


class FournisseurInjoignableTests(BaseOidcTest):
    def test_aucune_exception_quand_tout_est_injoignable(self):
        with self.hote_injoignable():
            self.assertIsNone(oidc.configuration_fournisseur(config()))
            self.assertTrue(
                oidc.url_autorisation(config(), "etat", "defi").startswith(ISSUER)
            )
            self.assertTrue(oidc.url_deconnexion(config()).startswith(ISSUER))
            self.assertIsNone(oidc.echanger_code(config(), "code", "verifier"))
            self.assertIsNone(oidc.verifier_id_token(config(), signer(revendications())))

    def test_requete_json_reelle_ne_leve_jamais(self):
        try:
            import requests  # noqa: F401
        except Exception:
            self.skipTest("requests non installé")

        # La fonction d'origine, avant le transport simulé posé par setUp.
        statut, charge = REQUETE_JSON_ORIGINELLE(
            "GET", "http://127.0.0.1:1/jwks", timeout=0.2
        )
        self.assertIsNone(statut)
        self.assertIsNone(charge)


if __name__ == "__main__":
    unittest.main(verbosity=2)
