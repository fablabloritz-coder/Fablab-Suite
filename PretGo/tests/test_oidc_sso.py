"""Tests PretGo : connexion unique FabDesk (OIDC), fournisseur simulé.

Aucun appel réseau : les fonctions du socle ``fabsuite_core.oidc`` qui parlent
au fournisseur sont remplacées par des doubles. Les tests couvrent le parcours
complet (state/nonce/PKCE), les refus et l'inertie quand le SSO est désactivé.

    cd PretGo && python3 -m unittest discover -s tests -p 'test_oidc_sso.py' -v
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
REDIRECT_URL = "https://pretgo.example/oidc/callback"

ENV_SSO = {
    "FABSUITE_OIDC_ENABLED": "1",
    "FABSUITE_OIDC_ISSUER": ISSUER,
    "FABSUITE_OIDC_CLIENT_ID": "pretgo",
    "FABSUITE_OIDC_CLIENT_SECRET": "secret-de-test",
    "FABSUITE_OIDC_REDIRECT_URL": REDIRECT_URL,
}

URL_AUTORISATION = f"{ISSUER}/protocol/openid-connect/auth"
URL_DECONNEXION = f"{ISSUER}/protocol/openid-connect/logout"

LOCAL_PASSWORD = "PretGo-Local-2026!"


def _claims(nonce="nonce-ok", groupes=()):
    return {
        "sub": "utilisateur-1",
        "name": "Alice Fablab",
        "preferred_username": "alice",
        "email": "alice@example.org",
        "groups": list(groupes),
        "nonce": nonce,
    }


class PretGoOidcSsoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.mkdtemp(prefix="pretgo-oidc-")
        os.environ.setdefault("TESTING", "1")
        import database as app_database

        cls._orig_data = app_database.DATA_DIR
        cls._orig_db = app_database.DATABASE_PATH
        app_database.DATA_DIR = cls._tmpdir
        app_database.DATABASE_PATH = os.path.join(cls._tmpdir, "pretgo_oidc.db")
        app_database.init_db()

        import app as app_module

        app_module.app.config.update(TESTING=True)
        cls.app = app_module.app
        cls.client = app_module.app.test_client()
        cls._isoler_auth()

        from routes import oidc as sso_module

        cls.sso = sso_module
        from fabsuite_core import sso_mode as sso_mode_module

        cls.sso_mode = sso_mode_module

    @classmethod
    def _isoler_auth(cls):
        store = cls.app.extensions["fabsuite_auth"]
        cls._orig_auth = (store.data_dir, store.path)
        store.data_dir = cls._tmpdir
        store.path = os.path.join(cls._tmpdir, "admin_auth.json")
        ok, message = store.reset_password(LOCAL_PASSWORD)
        if not ok:
            raise RuntimeError(message)
        journal = cls.app.extensions.get("fabsuite_audit")
        cls._orig_audit = None
        if journal is not None:
            cls._orig_audit = (journal.data_dir, journal.path)
            journal.data_dir = cls._tmpdir
            journal.path = os.path.join(cls._tmpdir, "audit.log")

    @classmethod
    def tearDownClass(cls):
        import database as app_database

        store = cls.app.extensions["fabsuite_auth"]
        store.data_dir, store.path = cls._orig_auth
        journal = cls.app.extensions.get("fabsuite_audit")
        if journal is not None and cls._orig_audit is not None:
            journal.data_dir, journal.path = cls._orig_audit
        app_database.DATA_DIR = cls._orig_data
        app_database.DATABASE_PATH = cls._orig_db
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    # ── Aides ──────────────────────────────────────────────────────────────

    def setUp(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        self.appels = {}
        # Par défaut, fournisseur simulé injoignable : mode secours, le
        # formulaire local reste affiché. Les tests SSO choisissent leur sonde.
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
        self.assertEqual(captures["config"].client_id, "pretgo")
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
        # Keycloak ne donne plus l'administration : les droits viennent du
        # profil de l'Annuaire, résolu à la requête suivante.
        self.assertEqual(session["admin_role"], "user")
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
        self._activer_sso()
        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims(groupes=("fablab-membres",)))

        response = self.client.get("/oidc/callback?code=code-ok&state=etat-ok")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), "/admin")
        session = self._session()
        self.assertTrue(session["admin_logged_in"])
        self.assertEqual(session["admin_username"], "Alice Fablab")
        self.assertEqual(session["admin_role"], "user")
        # Sans fiche ni profil dans l'Annuaire, aucun droit : refus clair.
        refus = self.client.get("/admin")
        self.assertEqual(refus.status_code, 403)
        self.assertIn("Accès refusé", refus.get_data(as_text=True))

    def test_pret_trace_le_compte_keycloak_sans_toucher_aux_anciennes_lignes(self):
        import database as app_database

        self._activer_sso()
        conn = app_database.get_db()
        try:
            personne_id = conn.execute(
                "INSERT INTO personnes (nom, prenom, email, categorie) "
                "VALUES ('Petit', 'Lina', 'lina.oidc@example.org', 'eleve')"
            ).lastrowid
            materiel_id = conn.execute(
                "INSERT INTO inventaire (numero_inventaire, type_materiel, etat, actif) "
                "VALUES ('OIDC-A', 'Informatique', 'disponible', 1)"
            ).lastrowid
            ancien_id = conn.execute(
                "INSERT INTO prets (personne_id, descriptif_objets, date_emprunt, "
                "duree_pret_jours, type_duree, retour_confirme, "
                "modifie_par_cle, modifie_par_nom) "
                "VALUES (?, 'Ancien', '2026-01-01 10:00:00', 7, 'jours', 1, "
                "'admin', 'Ancien Nom')",
                (personne_id,),
            ).lastrowid
            conn.commit()
        finally:
            conn.close()

        self._preparer_callback()
        self._faux_echange()
        self._faux_verificateur(_claims())
        self.assertEqual(
            self.client.get("/oidc/callback?code=code-ok&state=etat-ok").status_code,
            302,
        )

        droits_pret = {"resolver": lambda sub, username, *_: {
            "droits": [
                "pretgo.consulter", "pretgo.loan.create", "pretgo.loan.return",
            ],
            "source": "annuaire",
        }}
        with mock.patch.dict(self.app.extensions["fabsuite_droits"], droits_pret):
            creation = self.client.post(
                "/nouveau-pret",
                data={
                    "personne_id": str(personne_id),
                    "linked_items_description[]": "Informatique (OIDC-A)",
                    "linked_items_materiel_id[]": str(materiel_id),
                    "duree_type": "jours",
                    "duree_jours": "7",
                },
            )
        self.assertIn(creation.status_code, (200, 302), creation.get_data(as_text=True))

        conn = app_database.get_db()
        try:
            pret = conn.execute(
                "SELECT * FROM prets WHERE id > ? ORDER BY id DESC LIMIT 1", (ancien_id,)
            ).fetchone()
            ancien = conn.execute(
                "SELECT * FROM prets WHERE id = ?", (ancien_id,)
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(pret)
        self.assertEqual(pret["modifie_par_cle"], "utilisateur-1")
        self.assertEqual(pret["modifie_par_nom"], "Alice Fablab")
        self.assertEqual(pret["modifie_sur_poste_id"], "")
        self.assertEqual(pret["modifie_sur_poste_nom"], "")
        # L'ancienne ligne garde son historique écrit.
        self.assertEqual(ancien["modifie_par_cle"], "admin")
        self.assertEqual(ancien["modifie_par_nom"], "Ancien Nom")

        with mock.patch.dict(self.app.extensions["fabsuite_droits"], droits_pret):
            retour = self.client.post(f"/retour/{pret['id']}", data={})
        self.assertEqual(retour.status_code, 302)
        conn = app_database.get_db()
        try:
            pret_retour = conn.execute(
                "SELECT * FROM prets WHERE id = ?", (pret["id"],)
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(pret_retour["retour_confirme"], 1)
        self.assertEqual(pret_retour["modifie_par_cle"], "utilisateur-1")
        self.assertEqual(pret_retour["modifie_par_nom"], "Alice Fablab")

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
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True

        response = self.client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._localiser(response), URL_DECONNEXION)
        self.assertNotIn("admin_logged_in", self._session())

    def test_deconnexion_en_mode_secours_reste_locale(self):
        self._activer_sso()
        self._sonde(False)
        self._patch("url_deconnexion", return_value=URL_DECONNEXION)
        with self.client.session_transaction() as sess:
            sess["admin_logged_in"] = True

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
