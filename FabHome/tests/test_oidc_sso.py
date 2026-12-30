"""Tests FabHome : connexion unique FabDesk (OIDC), fournisseur simulé.

Aucun appel réseau : les fonctions du socle ``fabsuite_core.oidc`` qui parlent
au fournisseur sont remplacées par des doubles. Les tests couvrent le parcours
complet (state/nonce/PKCE), les refus et l'inertie quand le SSO est désactivé.

    cd FabHome && python3 -m unittest discover -s tests -p 'test_oidc_sso.py' -v
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

ISSUER = "https://authdesk.example/realms/fabdesk"
REDIRECT_URL = "https://fabhome.example/oidc/callback"

LOCAL_PASSWORD = "FabHome-Local-2026!"

ENV_SSO = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": ISSUER,
    "FABSUITE_OIDC_CLIENT_ID": "fabhome",
    "FABSUITE_OIDC_CLIENT_SECRET": "secret-de-test",
    "FABSUITE_OIDC_REDIRECT_URL": REDIRECT_URL,
}

URL_AUTORISATION = f"{ISSUER}/protocol/openid-connect/auth"
URL_DECONNEXION = f"{ISSUER}/protocol/openid-connect/logout"


def _claims(nonce="nonce-ok", groupes=(), sub="utilisateur-1",
            username="alice", email="alice@example.org"):
    return {
        "sub": sub,
        "name": "Alice Fablab",
        "preferred_username": username,
        "email": email,
        "groups": list(groupes),
        "nonce": nonce,
    }


class FabHomeOidcSsoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="fabhome-oidc-")
        cls._old_db = os.environ.get("FABHOME_DB")
        cls._old_data = os.environ.get("FABHOME_DATA")
        os.environ["FABHOME_DB"] = os.path.join(cls._tmpdir, "fabhome_oidc.db")
        os.environ["FABHOME_DATA"] = cls._tmpdir

        import models as fabhome_models

        fabhome_models.DB_PATH = os.environ["FABHOME_DB"]
        fabhome_models.init_db()
        cls.models = fabhome_models

        import app as app_module

        app_module.app.config["TESTING"] = True
        cls.app = app_module.app
        store = cls.app.extensions["fabsuite_auth"]
        cls._orig_store = (store.data_dir, store.path)
        store.data_dir = cls._tmpdir
        store.path = os.path.join(cls._tmpdir, "admin_auth.json")
        cls.client = app_module.app.test_client()
        ok, message = store.reset_password(
            LOCAL_PASSWORD
        )
        if not ok:
            raise RuntimeError(message)

        from routes import oidc as sso_module

        cls.sso = sso_module
        import annuaire as annuaire_module

        cls.annuaire = annuaire_module
        from fabsuite_core import sso_mode as sso_mode_module

        cls.sso_mode = sso_mode_module

    @classmethod
    def tearDownClass(cls):
        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_store
        for key, value in (("FABHOME_DB", cls._old_db), ("FABHOME_DATA", cls._old_data)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ── Aides ──────────────────────────────────────────────────────────────

    def setUp(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        self.appels = {}
        # Par défaut, fournisseur simulé injoignable : mode secours, le
        # formulaire local (compte de secours configuré) reste affiché.
        self._sonde(False)

    def _sonde(self, repond=True):
        self.sso_mode.definir_sonde(lambda config: repond)
        self.sso_mode.reinitialiser_cache()
        # Remplit le cache comme le ferait une requête précédente.
        self.sso_mode.etat_actuel(attendre=True)
        self.addCleanup(self.sso_mode.definir_sonde, None)
        self.addCleanup(self.sso_mode.reinitialiser_cache)

    def tearDown(self):
        self.sso_mode.definir_sonde(None)
        self.sso_mode.reinitialiser_cache()

    def _env(self, valeurs):
        patcher = mock.patch.dict(os.environ, valeurs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _activer_sso(self):
        self._env(ENV_SSO)

    def _desactiver_sso(self):
        self._env({"FABSUITE_OIDC_ENABLED": "0"})

    def _patch(self, nom, **kwargs):
        patcher = mock.patch.object(self.sso.oidc, nom, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _faux_echange(self, jetons=None):
        self.appels = {}
        jetons = jetons or self.sso.oidc.Jetons(
            access_token="acces-simule",
            refresh_token="refresh-simule",
            id_token="id-token-simule",
            type_jeton="Bearer",
            expire_dans=300,
        )

        def echanger(config, code, verifier):
            self.appels["echange"] = (config, code, verifier)
            return jetons

        self._patch("echanger_code", side_effect=echanger)
        return jetons

    def _faux_verificateur(self, revendications):
        def verifier(config, id_token):
            self.appels["jeton"] = id_token
            return revendications

        self._patch("verifier_id_token", side_effect=verifier)

    def _preparer_callback(self, next_url="/admin"):
        with self.client.session_transaction() as sess:
            sess["oidc_state"] = "etat-ok"
            sess["oidc_nonce"] = "nonce-ok"
            sess["oidc_code_verifier"] = "verifier-ok"
            sess["oidc_next"] = next_url

    def _session(self):
        with self.client.session_transaction() as sess:
            return dict(sess)

    def _localiser(self, response):
        return response.headers.get("Location", "")

    # ── SSO désactivé ──────────────────────────────────────────────────────

    def test_desactive_routes_absentes_et_page_inchangee(self):
        self._desactiver_sso()

        self.assertEqual(self.client.get("/oidc/login").status_code, 404)
        self.assertEqual(self.client.get("/oidc/callback").status_code, 404)

        page = self.client.get("/admin/login")
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Se connecter", texte)
        self.assertNotIn("FabDesk", texte)
        self.assertNotIn("data-fabsuite-sso", texte)

    def test_configuration_incomplete_ne_change_rien(self):
        self._env({"FABSUITE_OIDC_ENABLED": "1"})

        self.assertEqual(self.client.get("/oidc/login").status_code, 404)
        self.assertNotIn(
            "FabDesk", self.client.get("/admin/login").get_data(as_text=True)
        )

    # ── Démarrage du parcours ──────────────────────────────────────────────

    def test_login_redirige_avec_state_nonce_et_pkce(self):
        self._activer_sso()
        captures = {}

        def url_autorisation(config, state, defi):
            captures.update(config=config, state=state, defi=defi)
            return URL_AUTORISATION

        self._patch("url_autorisation", side_effect=url_autorisation)

        response = self.client.get("/oidc/login?next=/admin")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(self._localiser(response).startswith(URL_AUTORISATION + "?"))
        session = self._session()
        self.assertEqual(session["oidc_state"], captures["state"])
        self.assertEqual(session["oidc_next"], "/admin")
        self.assertEqual(
            self.sso.oidc.defi_pkce(session["oidc_code_verifier"]), captures["defi"]
        )
        self.assertIn("nonce=" + session["oidc_nonce"], self._localiser(response))
        self.assertEqual(captures["config"].client_id, "fabhome")
        self.assertEqual(captures["config"].admin_group, "")

    def test_login_ignore_un_next_externe(self):
        self._activer_sso()
        self._patch("url_autorisation", side_effect=lambda config, state, defi: URL_AUTORISATION)

        self.client.get("/oidc/login?next=//evil.example")
        session = self._session()
        self.assertEqual(session["oidc_next"], "/")

        self._faux_echange()
        self._faux_verificateur(_claims(nonce=session["oidc_nonce"]))
        response = self.client.get("/oidc/callback?code=c&state=" + session["oidc_state"])
        self.assertEqual(self._localiser(response), "/")

    def test_login_avec_prompt_force_la_saisie_d_un_compte(self):
        self._activer_sso()
        self._patch("url_autorisation", side_effect=lambda config, state, defi: URL_AUTORISATION)

        response = self.client.get("/oidc/login?next=/&prompt=login")

        self.assertEqual(response.status_code, 302)
        self.assertIn("prompt=login", self._localiser(response))
        self.assertIn("nonce=", self._localiser(response))

    def test_login_ignore_un_prompt_inconnu(self):
        self._activer_sso()
        self._patch("url_autorisation", side_effect=lambda config, state, defi: URL_AUTORISATION)

        response = self.client.get("/oidc/login?prompt=autre")

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("prompt=", self._localiser(response))

    def test_login_quand_deja_connecte_redirige_sans_nouvel_etat(self):
        self._activer_sso()
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["session_version"] = self.app.extensions["fabsuite_auth"].session_version()

        response = self.client.get("/oidc/login?next=/admin")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/")
        self.assertNotIn("oidc_state", self._session())

    def test_parcours_complet_login_puis_callback(self):
        self._activer_sso()
        self._patch(
            "url_autorisation",
            side_effect=lambda config, state, defi: URL_AUTORISATION,
        )

        demarrage = self.client.get("/oidc/login?next=/admin")
        self.assertEqual(demarrage.status_code, 302)
        session = self._session()

        self._faux_echange()
        self._faux_verificateur(_claims(nonce=session["oidc_nonce"]))
        retour = self.client.get(
            f"/oidc/callback?code=code-ok&state={session['oidc_state']}"
        )

        self.assertEqual(retour.status_code, 302)
        self.assertEqual(self._localiser(retour), "/admin")
        self.assertTrue(self._session()["admin_logged_in"])

    def test_connexion_locale_fermee_en_mode_keycloak(self):
        self._activer_sso()
        self._sonde(True)

        response = self.client.post(
            "/admin/login",
            data={"username": "admin", "password": LOCAL_PASSWORD},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(self._localiser(response).startswith("/oidc/login"))
        self.assertNotIn("admin_logged_in", self._session())

    def test_secours_local_par_lien_discret_en_mode_keycloak(self):
        self._activer_sso()
        self._sonde(True)
        page = self.client.get("/admin/login?secours=1")
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("<form", texte)
        self.assertIn("Connexion locale de secours", texte)
        response = self.client.post(
            "/admin/login",
            data={
                "username": "admin",
                "password": LOCAL_PASSWORD,
                "secours": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("/oidc/login", self._localiser(response))
        self.assertTrue(self._session()["admin_logged_in"])

    # ── Bouton de la page de connexion ─────────────────────────────────────

    def test_bouton_affiche_quand_configure(self):
        self._activer_sso()
        self._sonde(True)

        page = self.client.get("/admin/login")
        texte = page.get_data(as_text=True)

        self.assertEqual(page.status_code, 200)
        self.assertIn("Se connecter avec FabDesk (Keycloak)", texte)
        self.assertIn('data-fabsuite-sso="page"', texte)
        self.assertIn('href="/oidc/login', texte)
        self.assertIn("Keycloak indisponible ?", texte)
        # En mode Keycloak, aucun formulaire local n'est proposé.
        self.assertNotIn("<form", texte)
        self.assertNotIn('name="password"', texte)
        self.assertEqual(texte.count("Se connecter avec FabDesk"), 1)

    def test_erreur_locale_en_secours_garde_le_lien_keycloak(self):
        self._activer_sso()
        self._sonde(False)

        page = self.client.post(
            "/admin/login", data={"username": "admin", "password": "faux"}
        )
        texte = page.get_data(as_text=True)

        self.assertEqual(page.status_code, 200)
        self.assertIn("incorrect", texte.lower())
        self.assertIn("Mode secours", texte)
        self.assertIn("Réessayer la connexion Keycloak", texte)

    def test_bouton_conserve_le_next(self):
        self._activer_sso()
        self._sonde(True)

        texte = self.client.get("/admin/login?next=/admin").get_data(as_text=True)

        self.assertIn("next=", texte)
        self.assertIn("admin", texte)

    # ── Callback ───────────────────────────────────────────────────────────

    def test_callback_cree_la_session_admin(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims())

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        self.assertEqual(session["oidc_sub"], "utilisateur-1")
        self.assertEqual(session["admin_username"], "Alice Fablab")
        self.assertEqual(session["oidc_email"], "alice@example.org")
        self.assertEqual(session["oidc_username"], "alice")
        self.assertFalse(session["must_change_password"])
        self.assertEqual(
            session["session_version"],
            self.app.extensions["fabsuite_auth"].session_version(),
        )
        self.assertEqual(self.appels["echange"][1:], ("code-ok", "verifier-ok"))
        self.assertEqual(self.appels["jeton"], "id-token-simule")
        # Les valeurs à usage unique ne restent pas en session.
        self.assertNotIn("oidc_state", session)
        self.assertNotIn("oidc_nonce", session)
        self.assertNotIn("oidc_code_verifier", session)

    def test_callback_state_faux_refuse(self):
        self._activer_sso()
        self._preparer_callback()
        self._patch(
            "echanger_code",
            side_effect=AssertionError("aucun échange ne doit avoir lieu"),
        )

        response = self.client.get("/oidc/callback?code=code-ok&state=faux")

        self.assertEqual(response.status_code, 302)
        self.assertIn("sso_error=state", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())
        message = self.client.get(self._localiser(response)).get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", message)

    def test_refus_sso_ouvre_la_connexion_locale_de_secours(self):
        self._activer_sso()
        self._sonde(True)
        self._preparer_callback()
        self._patch(
            "echanger_code",
            side_effect=AssertionError("aucun échange ne doit avoir lieu"),
        )

        response = self.client.get("/oidc/callback?code=code-ok&state=faux")

        self.assertIn("sso_error=state", self._localiser(response))
        page = self.client.get(self._localiser(response)).get_data(as_text=True)
        self.assertIn("La connexion SSO n'a pas abouti", page)
        self.assertIn("Utiliser la connexion locale de secours", page)
        repli = self.client.get("/admin/login?secours=1")
        self.assertEqual(repli.status_code, 200)
        self.assertIn("<form", repli.get_data(as_text=True))

    def test_callback_sans_state_en_session_refuse(self):
        self._activer_sso()

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertIn("sso_error=state", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())

    def test_callback_jeton_invalide_refuse(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(None)

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertIn("sso_error=jeton", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())

    def test_callback_nonce_different_refuse(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(nonce="autre-nonce"))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertIn("sso_error=nonce", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())

    def test_callback_accepte_un_compte_sans_groupe_keycloak(self):
        """Keycloak ne porte aucun rôle : un compte valide ouvre la session."""
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(groupes=("quelconque",)))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        self.assertEqual(session["oidc_sub"], "utilisateur-1")
        self.assertNotIn("oidc_fiche_id", session)

    def test_callback_rattache_la_fiche_annuaire_par_compte_en_lecture_seule(self):
        self._activer_sso()
        human_id, errors = self.annuaire.create_humain(
            {
                "nom": "Fablab",
                "prenom": "Alice",
                "courriel": "ALICE@example.org",
                "type": "enseignant",
                "acces": "sso",
                "statut": "actif",
            }
        )
        self.assertFalse(errors)
        profils = self.annuaire.list_profils()
        profil_code = profils[0]["code"] if profils else ""
        if profil_code:
            self.annuaire.set_human_profil(human_id, profil_code)
        self.assertEqual(
            self.annuaire.set_human_compte_keycloak(
                human_id, "sub-rattache", "alice"), "")
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(sub="sub-rattache"))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertEqual(session["oidc_fiche_id"], human_id)
        self.assertEqual(session["oidc_profil"], profil_code)
        self.assertTrue(session["oidc_annuaire_rattache"])
        # La fiche et ses droits n'ont pas été modifiés par la connexion.
        fiche = self.annuaire.get_humain(human_id)
        self.assertEqual(fiche["courriel"], "ALICE@example.org")
        self.assertEqual(fiche["profil_code"], profil_code)
        self.assertEqual(fiche["keycloak_sub"], "sub-rattache")

    def test_courriel_partage_ne_rattache_aucune_fiche(self):
        self._activer_sso()
        for _ in range(2):
            self.annuaire.create_humain(
                {
                    "nom": "Partage",
                    "courriel": "alice@example.org",
                    "type": "externe",
                    "acces": "aucun",
                    "statut": "actif",
                }
            )
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims())

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertNotIn("oidc_fiche_id", session)
        self.assertEqual(session.get("oidc_profil"), "")
        self.assertFalse(session.get("oidc_annuaire_rattache"))

    def test_compte_sans_personne_rattachee_n_a_ni_profil_ni_droit_et_avertit(self):
        self._activer_sso()
        human_id, errors = self.annuaire.create_humain(
            {
                "nom": "Fablab",
                "prenom": "Alice",
                "courriel": "alice@example.org",
                "type": "enseignant",
                "acces": "sso",
                "statut": "actif",
            }
        )
        self.assertFalse(errors)
        self.annuaire.set_human_profil(human_id, "administrateur")
        # Même avec un courriel identique, aucun rattachement implicite :
        # seul un compte explicitement lié par son sub donne un profil.
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(
            sub="compte-sans-personne", username="alice"))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        self.assertNotIn("oidc_fiche_id", session)
        self.assertEqual(session.get("oidc_profil"), "")
        self.assertFalse(session.get("oidc_annuaire_rattache"))
        page = self.client.get("/")
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("data-sso-sans-annuaire", texte)
        self.assertIn("Compte Keycloak à rattacher", texte)
        self.assertNotIn("Rattacher ce compte à une fiche", texte)
        self.assertNotIn("aucun profil, aucun droit", texte.lower())
        self.assertNotIn("sans personne rattachée", texte.lower())
        # Sans fiche ni profil, l'Annuaire n'est plus lisible (refus clair).
        annuaire = self.client.get("/annuaire")
        self.assertEqual(annuaire.status_code, 403)
        self.assertNotIn("Fablab", annuaire.get_data(as_text=True))

    def test_compte_admin_partage_reconnu_sans_fiche_et_sans_avertissement(self):
        self._activer_sso()
        self._env({"FABSUITE_ADMIN_PARTAGE_USERNAME": "service-partage-test"})
        # Même si une fiche portait par erreur ce compte, il reste hors Annuaire.
        human_id, errors = self.annuaire.create_humain(
            {
                "nom": "Service",
                "prenom": "Partage",
                "type": "externe",
                "acces": "aucun",
                "statut": "actif",
            }
        )
        self.assertFalse(errors)
        self.annuaire.set_human_compte_keycloak(
            human_id, "sub-service-partage", "service-partage-test")
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(
            sub="sub-service-partage", username="service-partage-test"))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        self.assertEqual(session.get("oidc_username"), "service-partage-test")
        self.assertNotIn("oidc_admin_partage", session)
        self.assertNotIn("oidc_fiche_id", session)
        self.assertFalse(session["oidc_annuaire_rattache"])
        for chemin in ("/", "/annuaire"):
            page = self.client.get(chemin)
            texte = page.get_data(as_text=True)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("data-sso-sans-annuaire", texte)
            self.assertNotIn("Compte Keycloak à rattacher", texte)
        guide = self.client.get(
            "/annuaire/rattacher-compte?compte=service-partage-test"
        )
        texte_guide = guide.get_data(as_text=True)
        self.assertEqual(guide.status_code, 200)
        self.assertIn("hors Annuaire", texte_guide)
        self.assertIn("Compte administrateur partagé", texte_guide)
        self.assertNotIn("Un compte Keycloak sans fiche est", texte_guide)
        self.assertNotIn("Rattacher à cette fiche", texte_guide)

    def test_session_ancienne_sans_marqueur_reconnait_admin_partage(self):
        # Session ouverte avant l'ajout du contrôle : ni marqueur de session
        # admin partagé ni fiche, mais le nom Keycloak est celui de la config.
        self._activer_sso()
        self._env({
            "FABSUITE_ADMIN_PARTAGE_USERNAME": "admin",
            "FABSUITE_KEYCLOAK_COMPTES_MODE": "simule",
            "FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON": (
                '[{"sub": "sub-admin", "username": "admin"},'
                ' {"sub": "sub-alice", "username": "alice"}]'
            ),
        })
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_role"] = "admin"
            sess["admin_username"] = "Compte admin FabLab Suite"
            sess["oidc_sub"] = "sub-admin"
            sess["oidc_username"] = "admin"
            sess["oidc_email"] = ""
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()

        for chemin in ("/", "/annuaire"):
            page = self.client.get(chemin)
            texte = page.get_data(as_text=True)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("data-sso-sans-annuaire", texte)
            self.assertNotIn("Compte Keycloak à rattacher", texte)
            self.assertNotIn("aucun profil, aucun droit", texte.lower())
        annuaire = self.client.get("/annuaire").get_data(as_text=True)
        self.assertIn("1 compte Keycloak à rattacher", annuaire)
        self.assertIn("compte=alice", annuaire)
        self.assertNotIn("compte=admin", annuaire)
        guide = self.client.get("/annuaire/rattacher-compte?compte=admin")
        texte_guide = guide.get_data(as_text=True)
        self.assertEqual(guide.status_code, 200)
        self.assertIn("hors Annuaire", texte_guide)
        self.assertIn("Compte administrateur partagé", texte_guide)
        self.assertNotIn("Un compte Keycloak sans fiche est", texte_guide)
        self.assertNotIn("Rattacher à cette fiche", texte_guide)

    def test_nom_affiche_admin_ne_masque_pas_le_bandeau_d_un_compte_personnel(self):
        self._activer_sso()
        self._env({
            "FABSUITE_ADMIN_PARTAGE_USERNAME": "admin",
            "FABSUITE_KEYCLOAK_COMPTES_MODE": "simule",
            "FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON": (
                '[{"sub": "sub-admin", "username": "admin"},'
                ' {"sub": "sub-alice", "username": "alice"}]'
            ),
        })
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_role"] = "admin"
            sess["admin_username"] = "admin"
            sess["oidc_sub"] = "sub-alice"
            sess["oidc_username"] = "alice"
            sess["oidc_email"] = ""
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()

        page = self.client.get("/")
        texte = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("data-sso-sans-annuaire", texte)
        self.assertIn("Compte Keycloak à rattacher", texte)
        self.assertNotIn("aucun profil, aucun droit", texte.lower())
        annuaire = self.client.get("/annuaire")
        self.assertEqual(annuaire.status_code, 403)
        self.assertNotIn("compte=alice", annuaire.get_data(as_text=True))

    def test_callback_erreur_fournisseur_refusee(self):
        self._activer_sso()
        self._preparer_callback()
        self._patch(
            "echanger_code",
            side_effect=AssertionError("aucun échange ne doit avoir lieu"),
        )

        response = self.client.get(
            "/oidc/callback?error=access_denied&state=etat-ok"
        )

        self.assertIn("sso_error=refus", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())

    def test_callback_state_ne_peut_pas_etre_rejoue(self):
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims())

        premier = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")
        self.assertEqual(self._localiser(premier), "/admin")

        second = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")
        self.assertIn("sso_error=state", self._localiser(second))

    # ── Déconnexion ────────────────────────────────────────────────────────

    def test_deconnexion_sso_redirige_vers_le_fournisseur(self):
        self._activer_sso()
        self._sonde(True)
        appels = {}

        def url_deconnexion(config, **kwargs):
            appels.update(kwargs)
            return URL_DECONNEXION + "?retour=app"

        self._patch("url_deconnexion", side_effect=url_deconnexion)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
            sess["oidc_id_token"] = "id-token-simule"

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), URL_DECONNEXION + "?retour=app")
        self.assertEqual(appels.get("id_token_hint"), "id-token-simule")
        self.assertEqual(
            appels.get("post_logout_redirect_uri"), "https://fabhome.example/"
        )
        self.assertNotIn("admin_logged_in", self._session())

    def test_changer_de_profil_sso_ferme_keycloak_puis_force_la_saisie(self):
        """Changer de profil ne doit pas reconnecter le même compte en silence."""
        self._activer_sso()
        self._sonde(True)
        appels = {}

        def url_deconnexion(config, **kwargs):
            appels.update(kwargs)
            return URL_DECONNEXION + "?fin=session"

        self._patch("url_deconnexion", side_effect=url_deconnexion)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_username"] = "Alice Fablab"
            sess["admin_role"] = "user"
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
            sess["oidc_sub"] = "sub-alice"
            sess["oidc_id_token"] = "id-token-changement"

        sortie = self.client.get("/fabsuite/profil/changer")

        self.assertEqual(sortie.status_code, 302)
        self.assertEqual(self._localiser(sortie), URL_DECONNEXION + "?fin=session")
        self.assertEqual(appels.get("id_token_hint"), "id-token-changement")
        self.assertEqual(
            appels.get("post_logout_redirect_uri"), "https://fabhome.example/"
        )
        self.assertNotIn("admin_logged_in", self._session())

        # Retour du fournisseur sur l'application : écran de connexion.
        reprise = self.client.get("/")
        self.assertEqual(reprise.status_code, 302)
        cible = self._localiser(reprise)
        self.assertIn("/admin/login", cible)
        self.assertIn("changer=1", cible)
        self.assertNotIn("admin_logged_in", self._session())

        page = self.client.get(cible)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("prompt=login", html)
        self.assertIn("/oidc/login", html)
        # Le marqueur est consommé : la page de connexion ne boucle pas.
        self.assertNotIn("fabsuite_changement_profil", self._session())
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_changer_de_profil_compte_local_en_sso_demande_prompt_sans_logout(self):
        """Compte local en mode SSO : pas de fin de session fournisseur sans jeton."""
        self._activer_sso()
        self._sonde(True)
        self._patch(
            "url_deconnexion",
            side_effect=AssertionError("sans id_token, pas de logout fournisseur"),
        )
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_username"] = "admin"
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()

        sortie = self.client.get("/fabsuite/profil/changer")

        self.assertEqual(sortie.status_code, 302)
        self.assertIn("/admin/login", self._localiser(sortie))
        self.assertNotIn("admin_logged_in", self._session())
        # La reprise mène à l'écran de connexion avec prompt=login.
        reprise = self.client.get("/admin/login?next=%2F")
        self.assertEqual(reprise.status_code, 302)
        self.assertIn("changer=1", self._localiser(reprise))
        page = self.client.get(self._localiser(reprise))
        self.assertEqual(page.status_code, 200)
        self.assertIn("prompt=login", page.get_data(as_text=True))

    def test_changer_de_profil_sans_sso_reste_local(self):
        self._desactiver_sso()
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["admin_username"] = "admin"
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()

        sortie = self.client.get("/fabsuite/profil/changer")

        self.assertEqual(sortie.status_code, 302)
        self.assertIn("/admin/login", self._localiser(sortie))
        self.assertNotIn("changer=1", self._localiser(sortie))
        self.assertNotIn("admin_logged_in", self._session())

    def test_deconnexion_json_renvoie_l_url_avec_retour_dans_l_app(self):
        self._activer_sso()
        self._sonde(True)
        appels = {}

        def url_deconnexion(config, **kwargs):
            appels.update(kwargs)
            return URL_DECONNEXION + "?retour=json"

        self._patch("url_deconnexion", side_effect=url_deconnexion)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()
            sess["oidc_id_token"] = "id-token-json"

        response = self.client.get(
            "/admin/logout",
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"},
        )

        self.assertEqual(response.status_code, 200)
        donnees = response.get_json()
        self.assertEqual(donnees.get("sso_logout_url"), URL_DECONNEXION + "?retour=json")
        self.assertEqual(appels.get("id_token_hint"), "id-token-json")
        self.assertEqual(
            appels.get("post_logout_redirect_uri"), "https://fabhome.example/"
        )
        self.assertNotIn("admin_logged_in", self._session())

    def test_deconnexion_en_mode_secours_reste_locale(self):
        self._activer_sso()
        self._sonde(False)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True
            sess["session_version"] = self.app.extensions[
                "fabsuite_auth"
            ].session_version()

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", self._localiser(response))
        self.assertNotIn("admin_logged_in", self._session())

    def test_deconnexion_locale_sans_sso(self):
        self._desactiver_sso()

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        # La déconnexion porte le marqueur qui vide les brouillons de saisie.
        self.assertEqual(
            self._localiser(response).split("?")[0], "/admin/login"
        )
        self.assertIn("deconnexion=1", self._localiser(response))


if __name__ == "__main__":
    unittest.main(verbosity=2)
