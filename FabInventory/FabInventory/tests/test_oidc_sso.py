"""Parcours OIDC de FabInventory (P58), fournisseur simulé.

Aucun appel réseau : les fonctions de ``fabsuite_core.oidc`` qui parlent au
fournisseur sont remplacées par des doubles, comme dans les tests des quatre
autres applications. On couvre le parcours complet (state, nonce, PKCE), les
refus, l'inertie quand le SSO est désactivé, et la non-régression des rôles
FabInventory (admin unique, application entière réservée aux admins).
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-oidc-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests-oidc-sso-cle-longue-0123456789abcdef"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from app import app, get_db, init_db  # noqa: E402
from fabsuite_core import sso_mode  # noqa: E402
from tests.support import LOCAL_PASSWORD, login_admin, reset_temp_db, seed_admin  # noqa: E402
import oidc_routes  # noqa: E402

ISSUER = "https://authdesk.example/realms/fabdesk"
REDIRECT_URL = "https://fabinventory.example/oidc/callback"
ADMIN_GROUP = "fablab-admins"

ENV_SSO = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": ISSUER,
    "FABSUITE_OIDC_CLIENT_ID": "fabinventory",
    "FABSUITE_OIDC_CLIENT_SECRET": "secret-de-test",
    "FABSUITE_OIDC_REDIRECT_URL": REDIRECT_URL,
    "FABSUITE_OIDC_ADMIN_GROUP": ADMIN_GROUP,
}

URL_AUTORISATION = f"{ISSUER}/protocol/openid-connect/auth"
URL_DECONNEXION = f"{ISSUER}/protocol/openid-connect/logout"


def _claims(nonce="nonce-ok", groupes=(ADMIN_GROUP,)):
    return {
        "sub": "utilisateur-1",
        "name": "Alice Fablab",
        "email": "alice@example.org",
        "groups": list(groupes),
        "nonce": nonce,
    }


class FabInventoryOidcSsoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        with app.app_context():
            init_db()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db)
            seed_admin(get_db())
        sso_mode.reinitialiser_cache()
        sso_mode.definir_sonde(lambda config: True)

    def tearDown(self):
        sso_mode.definir_sonde(None)
        sso_mode.reinitialiser_cache()
        for cle in ENV_SSO:
            os.environ.pop(cle, None)

    # ── Aides ──────────────────────────────────────────────────────────────

    def _env(self, valeurs):
        patcher = mock.patch.dict(os.environ, valeurs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _activer_sso(self):
        self._env(ENV_SSO)

    def _patch(self, nom, **kwargs):
        patcher = mock.patch.object(oidc_routes.oidc, nom, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _faux_echange(self):
        jetons = oidc_routes.oidc.Jetons(
            access_token="acces-simule",
            refresh_token="refresh-simule",
            id_token="id-token-simule",
            type_jeton="Bearer",
            expire_dans=300,
        )
        self._patch("echanger_code", return_value=jetons)

    def _faux_verificateur(self, revendications):
        self._patch("verifier_id_token", return_value=revendications)

    def _session(self):
        with self.client.session_transaction() as sess:
            return dict(sess)

    def _localiser(self, response):
        return response.headers.get("Location", "")

    def _mode(self, fournisseur_repond=True):
        self._activer_sso()
        sso_mode.definir_sonde(lambda config: fournisseur_repond)
        sso_mode.reinitialiser_cache()
        return sso_mode.etat_actuel(attendre=True)

    def _preparer_callback(self, next_url="/admin/"):
        with self.client.session_transaction() as sess:
            sess["oidc_state"] = "etat-ok"
            sess["oidc_nonce"] = "nonce-ok"
            sess["oidc_code_verifier"] = "verifier-ok"
            sess["oidc_next"] = next_url

    # ── SSO désactivé ──────────────────────────────────────────────────────

    def test_desactive_routes_absentes_et_connexion_locale_intacte(self):
        self._env({"FABSUITE_OIDC_ENABLED": "0"})

        self.assertEqual(self.client.get("/oidc/login").status_code, 404)
        self.assertEqual(self.client.get("/oidc/callback").status_code, 404)

        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("<form", html)
        self.assertIn("Keycloak non configuré", html)

    # ── Démarrage du parcours ──────────────────────────────────────────────

    def test_login_redirige_avec_state_nonce_et_pkce(self):
        self._activer_sso()
        captures = {}

        def url_autorisation(config, state, defi):
            captures.update(config=config, state=state, defi=defi)
            return URL_AUTORISATION

        self._patch("url_autorisation", side_effect=url_autorisation)

        response = self.client.get("/oidc/login?next=/admin/")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(self._localiser(response).startswith(URL_AUTORISATION + "?"))
        session = self._session()
        self.assertEqual(session["oidc_state"], captures["state"])
        self.assertEqual(session["oidc_next"], "/admin/")
        self.assertEqual(
            oidc_routes.oidc.defi_pkce(session["oidc_code_verifier"]), captures["defi"]
        )
        self.assertIn("nonce=" + session["oidc_nonce"], self._localiser(response))
        self.assertEqual(captures["config"].client_id, "fabinventory")
        self.assertEqual(captures["config"].admin_group, ADMIN_GROUP)

    def test_login_ignore_un_next_externe(self):
        self._activer_sso()
        self._patch("url_autorisation", return_value=URL_AUTORISATION)

        self.client.get("/oidc/login?next=//evil.example")
        self.assertEqual(self._session()["oidc_next"], "/")

        session = self._session()
        self._faux_echange()
        self._faux_verificateur(_claims(nonce=session["oidc_nonce"]))
        response = self.client.get(
            f"/oidc/callback?code=c&state={session['oidc_state']}"
        )
        self.assertEqual(self._localiser(response), "/")

    def test_login_quand_deja_connecte_redirige_sans_nouvel_etat(self):
        self._activer_sso()
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True

        response = self.client.get("/oidc/login?next=/admin/")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/")
        self.assertNotIn("oidc_state", self._session())

    # ── Parcours complet ───────────────────────────────────────────────────

    def test_parcours_complet_ouvre_la_session_admin(self):
        self._activer_sso()
        self._patch("url_autorisation", return_value=URL_AUTORISATION)

        demarrage = self.client.get("/oidc/login?next=/admin/")
        self.assertEqual(demarrage.status_code, 302)
        session = self._session()

        self._faux_echange()
        self._faux_verificateur(_claims(nonce=session["oidc_nonce"]))
        retour = self.client.get(
            f"/oidc/callback?code=code-ok&state={session['oidc_state']}"
        )

        self.assertEqual(retour.status_code, 302)
        self.assertEqual(self._localiser(retour), "/admin/")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        # Keycloak ne donne plus l'administration : les droits viennent du
        # profil de l'Annuaire, résolu à la requête suivante.
        self.assertEqual(session["admin_role"], "user")
        self.assertEqual(session["oidc_sub"], "utilisateur-1")
        self.assertEqual(session["oidc_email"], "alice@example.org")
        self.assertEqual(session["admin_username"], "Alice Fablab")

        with app.app_context():
            expected_epoch = get_db().execute(
                "SELECT value FROM app_meta WHERE key = 'auth_epoch'"
            ).fetchone()
        epoch = int(expected_epoch["value"]) if expected_epoch else 0
        self.assertEqual(session["auth_epoch"], epoch)
        # Même politique de session que la connexion locale : l'inactivité
        # part de maintenant et la connexion SSO vaut identification.
        self.assertIn("last_activity", session)
        # Compte Keycloak ordinaire : pas de déverrouillage admin implicite.
        self.assertNotIn("admin_unlocked_at", session)

        # La session SSO est une vraie session admin : la garde par époque ne
        # la révoque pas et l'espace /admin répond, sans fiche Annuaire ni
        # création d'un compte local supplémentaire.
        with app.app_context():
            comptes_avant = get_db().execute(
                "SELECT COUNT(*) AS c FROM admin_users"
            ).fetchone()["c"]
        # Sans fiche ni profil dans l'Annuaire, aucun droit : refus clair.
        refus = self.client.get("/admin/")
        self.assertEqual(refus.status_code, 403)
        self.assertIn("Accès refusé", refus.get_data(as_text=True))
        self.assertEqual(self.client.get("/admin/comptes").status_code, 403)
        with app.app_context():
            comptes_apres = get_db().execute(
                "SELECT COUNT(*) AS c FROM admin_users"
            ).fetchone()["c"]
        self.assertEqual(comptes_apres, comptes_avant)

        # L'audit de connexion est écrit avec l'auteur issu de la session OIDC.
        with app.app_context():
            lignes = get_db().execute(
                "SELECT username, identifiant, target_label, summary FROM audit_log "
                "WHERE action = 'login_sso'"
            ).fetchall()
        self.assertEqual(len(lignes), 1)
        self.assertEqual(lignes[0]["username"], "Alice Fablab")
        self.assertEqual(lignes[0]["identifiant"], "utilisateur-1")
        self.assertEqual(lignes[0]["target_label"], "utilisateur-1")
        self.assertIn("FabDesk", lignes[0]["summary"])

    def test_identite_lue_par_current_identity(self):
        from app import _auteur_trace
        from fabsuite_core.identity import current_identity

        self._activer_sso()
        self._patch("url_autorisation", return_value=URL_AUTORISATION)
        self.client.get("/oidc/login")
        session = self._session()
        self._faux_echange()
        self._faux_verificateur(_claims(nonce=session["oidc_nonce"]))
        self.client.get(f"/oidc/callback?code=c&state={session['oidc_state']}")

        with app.test_request_context("/"):
            from flask import session as flask_session

            flask_session.update(self._session())
            identite = current_identity()
            auteur = _auteur_trace()
        self.assertEqual(identite.source, "sso")
        self.assertEqual(identite.identifiant, "utilisateur-1")
        self.assertEqual(identite.nom, "Alice Fablab")
        self.assertEqual(auteur, ("utilisateur-1", "Alice Fablab"))

    # ── Refus : jamais le formulaire local, jamais de boucle ───────────────

    def _refus(self, chemin="/oidc/callback?code=c&state=etat-ok"):
        self._activer_sso()
        sso_mode.definir_sonde(lambda config: True)
        sso_mode.reinitialiser_cache()
        sso_mode.etat_actuel(attendre=True)
        response = self.client.get(chemin)
        self.assertEqual(response.status_code, 302)
        location = self._localiser(response)
        self.assertIn("sso_error=", location)
        page = self.client.get(location)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", html)
        self.assertNotIn("<form", html)
        self.assertIn("/oidc/login", html)
        return html

    def test_state_invalide_refuse_sans_formulaire(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._refus("/oidc/callback?code=c&state=autre")

    def test_refus_du_fournisseur(self):
        self._activer_sso()
        self._preparer_callback()
        self._refus("/oidc/callback?error=access_denied")

    def test_echange_impossible(self):
        self._activer_sso()
        self._preparer_callback()
        self._patch("echanger_code", return_value=None)
        self._refus()

    def test_jeton_non_verifiable(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._patch("verifier_id_token", return_value=None)
        self._refus()

    def test_nonce_invalide(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(nonce="autre-nonce"))
        self._refus()

    def test_compte_hors_groupe_admin_accepte(self):
        # Keycloak ne porte aucun rôle : tout compte valide du realm ouvre la
        # session, comme dans FabHome, FabTrack, PretGo et FabBoard.
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(nonce="nonce-ok", groupes=()))
        response = self.client.get("/oidc/callback?code=c&state=etat-ok")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/admin/")
        self.assertTrue(self._session().get("admin_logged_in"))

    # ── Déconnexion ────────────────────────────────────────────────────────

    def test_deconnexion_termine_la_session_fournisseur_en_mode_sso(self):
        self._mode()
        login_admin(self.client)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), URL_DECONNEXION)
        self.assertFalse(self._session().get("admin_logged_in"))

    def test_deconnexion_reste_locale_en_mode_secours(self):
        self._mode(False)
        login_admin(self.client)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", self._localiser(response))
        self.assertFalse(self._session().get("admin_logged_in"))

    def test_deconnexion_json_en_mode_sso_expose_le_fournisseur(self):
        self._mode()
        login_admin(self.client)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)

        response = self.client.get(
            "/admin/logout?next=/admin/",
            headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["sso_logout_url"], URL_DECONNEXION)
        self.assertFalse(self._session().get("admin_logged_in"))

    def test_deconnexion_json_en_mode_secours_reste_locale(self):
        self._mode(False)
        login_admin(self.client)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)

        response = self.client.get(
            "/admin/logout?next=/admin/",
            headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertIsNone(payload["sso_logout_url"])
        self.assertIn("/admin/login", payload["login_url"])
        self.assertFalse(self._session().get("admin_logged_in"))

    # ── Non-régression des rôles et du portail ─────────────────────────────

    def test_role_inconnu_refuse(self):
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_role"] = "inconnu"
            sess["admin_username"] = "inconnu"
            sess["auth_epoch"] = 0

        self.assertEqual(self.client.get("/").status_code, 403)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.client.get("/api/software").status_code, 403)

    def test_portail_prof_supprime_et_donnees_conservees(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO prof_tokens (email, nom, token) VALUES (?,?,?)",
                ("prof@example.org", "Prof Test", "jeton-prof-ok"),
            )
            db.commit()

        self.assertEqual(self.client.get("/prof/jeton-prof-ok").status_code, 404)
        self.assertEqual(self.client.get("/prof/inconnu").status_code, 404)
        self.assertEqual(
            self.client.post("/api/prof/jeton-prof-ok/demandes", json={}).status_code,
            404,
        )
        with app.app_context():
            prof = get_db().execute(
                "SELECT nom FROM prof_tokens WHERE token = 'jeton-prof-ok'"
            ).fetchone()
        self.assertIsNotNone(prof)
        self.assertEqual(prof["nom"], "Prof Test")


if __name__ == "__main__":
    unittest.main()
