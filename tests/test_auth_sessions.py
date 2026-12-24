"""Tests de révocation et d'expiration des sessions communes.

`session_version` est additif : un fichier historique sans champ vaut 0. Un
reset CLI (ou un changement de mot de passe) incrémente la version et les
cookies plus anciens sont détruits au premier appel.

L'expiration par inactivité (`FABSUITE_SESSION_IDLE_MINUTES`, 1440 minutes
par défaut, 0 pour désactiver) ferme la session d'un poste resté sans
activité. Le cookie est persistant : fermer le navigateur ne déconnecte pas.

La zone des réglages d'administration a son propre verrou
(`FABSUITE_ADMIN_UNLOCK_MINUTES`, 30 minutes par défaut) : y entrer redemande
le mot de passe, les pages courantes ne demandent rien.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FABHOME = os.path.join(ROOT, "FabHome")
sys.path.insert(0, FABHOME)
try:
    from fabsuite_core.auth import admin_required, init_admin_auth  # noqa: E402
finally:
    # FabHome/tests est un paquet regulier : le laisser dans sys.path masquerait
    # le paquet `tests` racine importe par test_backup_states_js.
    try:
        sys.path.remove(FABHOME)
    except ValueError:
        pass

from flask import Flask, request  # noqa: E402

TEST_PASSWORD = "Test-Local-2026!"


class SessionVersionTests(unittest.TestCase):
    def setUp(self):
        # Mode SSO : le changement ne touche que le compte local, sans agent.
        # Le parcours « un changement, cinq applications » a ses propres tests
        # (tests/test_suite_password_bridge.py, FabHome/tests/test_password_suite.py).
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self.addCleanup(os.environ.pop, "FABSUITE_OIDC_ENABLED", None)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "session-version-test-secret-0123456789"
        self.app.config["TESTING"] = True

        @self.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        init_admin_auth(
            self.app, data_dir=self._tmp.name, app_name="sessiontest"
        )
        ok, message = self.app.extensions["fabsuite_auth"].reset_password(
            TEST_PASSWORD
        )
        self.assertTrue(ok, message)
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _client(self):
        return self.app.test_client()

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _data_path(self):
        return os.path.join(self._tmp.name, "admin_auth.json")

    def _bump(self):
        with open(self._data_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = int(data.get("session_version", 0)) + 1
        with open(self._data_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _audit_events(self):
        with open(
            os.path.join(self._tmp.name, "audit.log"), encoding="utf-8"
        ) as handle:
            return [json.loads(line)["event"] for line in handle if line.strip()]

    def test_fichier_initial_porte_la_version_zero(self):
        self._login(self._client())
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["session_version"], 0)

    def test_un_fichier_sans_version_reste_lisible(self):
        with open(self._data_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        data.pop("session_version")
        with open(self._data_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

        client = self._client()
        self._login(client)
        with client.session_transaction() as session:
            self.assertEqual(session["session_version"], 0)
        # Le changement de mot de passe incrémente depuis 0.
        response = client.post(
            "/admin/password",
            data={
                "current_password": TEST_PASSWORD,
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe enregistré", response.get_data(as_text=True))
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["session_version"], 1)

    def test_bump_externe_revoque_le_cookie_et_audite(self):
        client = self._client()
        self._login(client)
        self._bump()

        response = client.get("/secret")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        with client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))
        self.assertIn("session_revoked", self._audit_events())

    def test_changement_de_mot_de_passe_garde_la_session_courante(self):
        client = self._client()
        self._login(client)
        response = client.post(
            "/admin/password",
            data={
                "current_password": TEST_PASSWORD,
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe enregistré", response.get_data(as_text=True))
        with client.session_transaction() as session:
            self.assertEqual(session["session_version"], 1)
        self.assertEqual(client.get("/secret").status_code, 200)
        with open(self._data_path(), encoding="utf-8") as handle:
            self.assertTrue(json.load(handle)["must_change_password"] is False)

    def test_changement_de_mot_de_passe_revoque_les_autres_navigateurs(self):
        premier = self._client()
        second = self._client()
        self._login(premier)
        self._login(second)
        self.assertEqual(second.get("/secret").status_code, 200)

        response = premier.post(
            "/admin/password",
            data={
                "current_password": TEST_PASSWORD,
                "new_password": "nouveaupass",
                "confirm_password": "nouveaupass",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe enregistré", response.get_data(as_text=True))
        self.assertEqual(premier.get("/secret").status_code, 200)

        response = second.get("/secret")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertIn("session_revoked", self._audit_events())


class SessionIdleTests(unittest.TestCase):
    """Expiration après inactivité : refus, acceptation, désactivation."""

    ENV = "FABSUITE_SESSION_IDLE_MINUTES"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "session-idle-test-secret-0123456789"
        self.app.config["TESTING"] = True

        @self.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        @self.app.route("/api/secret")
        @admin_required
        def api_secret():
            return "ok"

        @self.app.route("/api/write", methods=["POST"])
        @admin_required
        def api_write():
            return "ecrit"

        init_admin_auth(self.app, data_dir=self._tmp.name, app_name="idletest")
        ok, message = self.app.extensions["fabsuite_auth"].reset_password(
            TEST_PASSWORD
        )
        self.assertTrue(ok, message)
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _age_session(self, client, seconds):
        """Recule l'heure de dernière activité du cookie de test."""
        with client.session_transaction() as session:
            session["last_activity"] = time.time() - seconds

    def _audit_events(self):
        path = os.path.join(self._tmp.name, "audit.log")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line)["event"] for line in handle if line.strip()]

    def test_session_inactive_est_refusee(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)

            response = client.get("/secret")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/login", location)
        self.assertIn("session=expired", location)
        self.assertIn("next=/secret", location)
        with client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))
        self.assertIn("session_expired_idle", self._audit_events())

        page = client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            "Session expirée après inactivité. Reconnectez-vous.",
            page.get_data(as_text=True),
        )

    def test_session_active_est_acceptee_et_ravivee(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 10 * 60)

            response = client.get("/secret")
            self.assertEqual(response.status_code, 200)
            with client.session_transaction() as session:
                self.assertGreater(session["last_activity"], time.time() - 60)

    def test_requete_de_fond_ne_reecrit_pas_le_cookie(self):
        """Un poll parti avant une confirmation ne peut plus écraser le cookie."""
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            nom = self.app.config["SESSION_COOKIE_NAME"]
            ancien = client.get_cookie(nom).value
            self._age_session(client, 10 * 60)

            reponse = client.get(
                "/api/secret",
                headers={
                    "Sec-Fetch-Dest": "empty",
                    "Sec-Fetch-Mode": "cors",
                },
            )
            self.assertEqual(reponse.status_code, 200)
            self.assertNotIn("Set-Cookie", reponse.headers)
            # La requête de fond n'a pas rajeuni last_activity.
            with client.session_transaction() as session:
                self.assertLess(session["last_activity"], time.time() - 9 * 60)

            # Une requête encore porteuse de l'ancien cookie (partie avant la
            # confirmation) ne renvoie pas non plus de Set-Cookie.
            retardataire = self.app.test_client()
            retardataire.set_cookie(nom, ancien)
            reponse = retardataire.get(
                "/api/secret",
                headers={
                    "Sec-Fetch-Dest": "empty",
                    "Sec-Fetch-Mode": "cors",
                },
            )
            self.assertEqual(reponse.status_code, 200)
            self.assertNotIn("Set-Cookie", reponse.headers)

    def test_defaut_de_24_heures_sans_variable(self):
        """Sans réglage, 2 h puis 23 h d'inactivité gardent la session ouverte."""
        with patch.dict(os.environ, {self.ENV: ""}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 2 * 3600)
            self.assertEqual(client.get("/secret").status_code, 200)

            self._age_session(client, 23 * 3600)
            self.assertEqual(client.get("/secret").status_code, 200)

            self._age_session(client, 24 * 3600 + 60)
            response = client.get("/secret")

        self.assertEqual(response.status_code, 302)
        self.assertIn("session=expired", response.headers["Location"])

    def test_session_survit_a_la_fermeture_du_navigateur(self):
        """Le cookie porte une date d'expiration : un nouveau navigateur le garde."""
        with patch.dict(os.environ, {self.ENV: ""}):
            client = self.app.test_client()
            response = self._login(client)
            cookie_name = self.app.config["SESSION_COOKIE_NAME"]
            entetes = "; ".join(response.headers.getlist("Set-Cookie"))
            self.assertIn("Expires=", entetes)
            self.assertEqual(self.app.config["SESSION_PERMANENT"], True)
            self.assertAlmostEqual(
                self.app.config["PERMANENT_SESSION_LIFETIME"].total_seconds(),
                24 * 3600,
                delta=2,
            )

            # Fermeture puis réouverture : seul le cookie persistant est repris.
            cookie = client.get_cookie(cookie_name)
            self.assertIsNotNone(cookie)
            nouveau = self.app.test_client()
            nouveau.set_cookie(cookie_name, cookie.value)
            self.assertEqual(nouveau.get("/secret").status_code, 200)

    def test_duree_du_cookie_suit_la_meme_variable(self):
        with patch.dict(os.environ, {self.ENV: "600"}):
            client = self.app.test_client()
            self._login(client)
            self.assertEqual(client.get("/secret").status_code, 200)
            self.assertAlmostEqual(
                self.app.config["PERMANENT_SESSION_LIFETIME"].total_seconds(),
                600 * 60,
                delta=2,
            )

    def test_ecriture_sans_session_reste_refusee(self):
        anonyme = self.app.test_client()
        response = anonyme.post("/api/write")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"], "Authentification administrateur requise")

        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self.assertEqual(client.post("/api/write").status_code, 200)

    def test_valeur_zero_desactive_l_expiration(self):
        with patch.dict(os.environ, {self.ENV: "0"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 12 * 3600)

            self.assertEqual(client.get("/secret").status_code, 200)

    def test_fichier_statique_ne_ravive_pas_la_session(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            self.assertIn(client.get("/static/absent.css").status_code, (404,))
            response = client.get("/secret")

        self.assertEqual(response.status_code, 302)
        self.assertIn("session=expired", response.headers["Location"])

    def test_api_expiree_repond_401_json(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            response = client.get("/api/secret")

        self.assertEqual(response.status_code, 401)
        payload = response.get_json()
        self.assertEqual(
            payload["error"], "Session expirée après inactivité. Reconnectez-vous."
        )
        self.assertIn("/admin/login", payload["login_url"])

    def test_next_externe_jamais_suivi(self):
        with patch.dict(os.environ, {self.ENV: "30"}):
            client = self.app.test_client()
            self._login(client)
            self._age_session(client, 31 * 60)
            client.get("/secret")
            response = client.post(
                "/admin/login",
                data={
                    "username": "admin",
                    "password": TEST_PASSWORD,
                    "next": "https://exemple.test/piege",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")


class AdminUnlockTests(unittest.TestCase):
    """Verrou court des réglages : mot de passe redemandé, 30 minutes."""

    ENV = "FABSUITE_ADMIN_UNLOCK_MINUTES"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "admin-unlock-test-secret-0123456789"
        self.app.config["TESTING"] = True

        @self.app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        @self.app.route("/")
        def accueil():
            return "accueil"

        @self.app.route("/parametres")
        @admin_required
        def parametres():
            return "reglages"

        @self.app.route("/api/settings/school-year", methods=["PUT"])
        @admin_required
        def api_settings():
            return "ok"

        @self.app.route("/api/lecture", methods=["GET", "PUT"])
        @admin_required
        def api_lecture():
            return "ok"

        @self.app.route("/api/mission", methods=["POST"])
        @admin_required
        def api_mission():
            return "mission creee"

        init_admin_auth(
            self.app,
            data_dir=self._tmp.name,
            app_name="unlocktest",
            admin_zone_paths=("/parametres", "/api/settings"),
            admin_zone_write_paths=("/api/lecture",),
        )
        ok, message = self.app.extensions["fabsuite_auth"].reset_password(
            TEST_PASSWORD
        )
        self.assertTrue(ok, message)
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _unlock(self, client, password=TEST_PASSWORD, next_url="/parametres"):
        return client.post(
            "/admin/unlock",
            data={"password": password, "next": next_url},
        )

    def test_connexion_ouvre_les_reglages_sans_seconde_identification(self):
        client = self.app.test_client()
        self._login(client)

        response = client.get("/parametres")

        # Une seule identification : la connexion ouvre la zone des réglages.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "reglages")

    def test_reglages_reverrouilles_redemandent_le_mot_de_passe(self):
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60

        response = client.get("/parametres")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/unlock", location)
        self.assertIn("next=/parametres", location)

        page = client.get(location)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Paramètres d'administration", page.get_data(as_text=True))

    def test_mot_de_passe_incorrect_laisse_la_zone_fermee(self):
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60

        response = self._unlock(client, password="faux")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Mot de passe incorrect.", response.get_data(as_text=True))
        self.assertEqual(client.get("/parametres").status_code, 302)

    def test_mot_de_passe_correct_ouvre_puis_expire_apres_30_minutes(self):
        client = self.app.test_client()
        self._login(client)

        response = self._unlock(client)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/parametres")
        self.assertEqual(client.get("/parametres").status_code, 200)

        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60
        self.assertEqual(client.get("/parametres").status_code, 302)

        # La session normale reste ouverte après le reverrouillage.
        self.assertEqual(client.get("/secret").status_code, 200)

    def test_pages_normales_ne_demandent_rien(self):
        client = self.app.test_client()
        self._login(client)

        self.assertEqual(client.get("/secret").status_code, 200)
        self.assertEqual(client.get("/").status_code, 200)

    def test_api_de_reglages_repond_403_avec_le_lien(self):
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60

        response = client.put("/api/settings/school-year")

        self.assertEqual(response.status_code, 403)
        payload = response.get_json()
        self.assertIn("/admin/unlock", payload["unlock_url"])

    def test_lecture_ouverte_ecriture_verrouillee(self):
        """Un écran qui lit son API à chaque chargement reste utilisable."""
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60

        self.assertEqual(client.get("/api/lecture").status_code, 200)
        response = client.put("/api/lecture")
        self.assertEqual(response.status_code, 403)
        self.assertIn("/admin/unlock", response.get_json()["unlock_url"])

    def test_le_verrou_des_reglages_ne_bloque_pas_une_ecriture_courante(self):
        """Créer une mission ou un prêt reste possible après le verrouillage."""
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["admin_unlocked_at"] = time.time() - 31 * 60

        self.assertEqual(client.get("/parametres").status_code, 302)
        response = client.post("/api/mission")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "mission creee")

    def test_deconnexion_porte_le_marqueur_de_vidage(self):
        client = self.app.test_client()
        self._login(client)

        response = client.get("/admin/logout")

        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/admin/login", location)
        self.assertIn("deconnexion=1", location)

    def test_deconnexion_json_garde_la_page_et_ferme_la_session(self):
        from urllib.parse import parse_qs, urlsplit

        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session["_csrf_token"] = "jeton-page"

        response = client.get(
            "/admin/logout?next=/secret",
            headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(
            payload["message"],
            "Le poste est verrouillé. La session est fermée.",
        )
        login = urlsplit(payload["login_url"])
        self.assertEqual(login.path, "/admin/login")
        self.assertEqual(parse_qs(login.query).get("next"), ["/secret"])
        self.assertIsNone(payload["sso_url"])
        self.assertIsNone(payload["sso_logout_url"])

        # Session administrateur fermée, jeton CSRF de la page conservé pour
        # que la prochaine écriture redemande la connexion.
        with client.session_transaction() as session:
            self.assertNotIn("admin_logged_in", session)
            self.assertNotIn("session_version", session)
            self.assertEqual(session.get("_csrf_token"), "jeton-page")

        protected = client.get("/secret")
        self.assertEqual(protected.status_code, 302)
        self.assertIn("/admin/login", protected.headers["Location"])
        self.assertIn("next=/secret", protected.headers["Location"])

    def test_deconnexion_json_expose_la_fin_de_session_sso_seulement_si_actif(self):
        import fabsuite_core.oidc as oidc_module
        import fabsuite_core.sso_mode as sso_module

        client = self.app.test_client()
        self._login(client)
        with patch.object(
            oidc_module, "configuration_depuis_env", return_value=object()
        ), patch.object(
            oidc_module, "url_deconnexion", return_value="https://idp.example/logout"
        ), patch.object(
            sso_module, "etat_actuel", return_value=sso_module.STATE_SSO
        ):
            actif = client.get(
                "/admin/logout?next=/secret",
                headers={"Accept": "application/json"},
            )
        self.assertEqual(actif.status_code, 200)
        self.assertEqual(
            actif.get_json()["sso_logout_url"],
            "https://idp.example/logout",
        )

        client = self.app.test_client()
        self._login(client)
        with patch.object(
            oidc_module, "configuration_depuis_env", return_value=object()
        ), patch.object(
            oidc_module, "url_deconnexion", return_value="https://idp.example/logout"
        ), patch.object(
            sso_module, "etat_actuel", return_value=sso_module.STATE_SECOURS
        ):
            secours = client.get(
                "/admin/logout?next=/secret",
                headers={"Accept": "application/json"},
            )
        self.assertEqual(secours.status_code, 200)
        self.assertIsNone(secours.get_json()["sso_logout_url"])
        self.assertIn("/admin/login", secours.get_json()["login_url"])

    def test_valeur_zero_desactive_le_verrou(self):
        with patch.dict(os.environ, {self.ENV: "0"}):
            client = self.app.test_client()
            self._login(client)
            self.assertEqual(client.get("/parametres").status_code, 200)

    def test_session_anterieure_sans_marqueur_reste_ouverte(self):
        """Une session ouverte avant la mise à jour n'est pas bloquée."""
        client = self.app.test_client()
        self._login(client)
        with client.session_transaction() as session:
            session.pop("admin_unlocked_at", None)

        self.assertEqual(client.get("/parametres").status_code, 200)

    def test_les_cinq_copies_du_module_sont_identiques(self):
        reference = os.path.join(ROOT, "FabHome", "fabsuite_core", "auth.py")
        with open(reference, "rb") as handle:
            expected = handle.read()
        copies = [
            os.path.join(ROOT, app, "fabsuite_core", "auth.py")
            for app in ("FabHome", "Fabtrack", "PretGo", "FabBoard")
        ]
        copies.append(
            os.path.join(
                ROOT, "FabInventory", "FabInventory", "fabsuite_core", "auth.py"
            )
        )
        for path in copies:
            with self.subTest(path=path):
                with open(path, "rb") as handle:
                    self.assertEqual(handle.read(), expected)


class DraftSavedTests(unittest.TestCase):
    """Un POST pleine page réussi dépose le marqueur d'effacement du brouillon."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "draft-test-secret-0123456789abcdef"
        self.app.config["TESTING"] = True

        @self.app.route("/saisie", methods=["POST"])
        def saisie():
            return "", 302, {"Location": "/termine"}

        init_admin_auth(
            self.app, data_dir=self._tmp.name, app_name="drafttest"
        )

    def test_redirection_apres_envoi_marque_la_page_d_origine(self):
        client = self.app.test_client()
        response = client.post(
            "/saisie", headers={"Referer": "/saisie"}
        )
        self.assertEqual(response.status_code, 302)
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        self.assertIn("fabsuite_brouillon_soumis=/saisie", cookies)

    def test_redirection_vers_la_connexion_ne_marque_rien(self):
        client = self.app.test_client()
        self.app.view_functions["saisie"] = lambda: (
            "",
            302,
            {"Location": "/admin/login?next=/saisie"},
        )
        response = client.post(
            "/saisie", headers={"Referer": "/saisie"}
        )
        self.assertNotIn(
            "fabsuite_brouillon_soumis",
            "; ".join(response.headers.getlist("Set-Cookie")),
        )


class ProxySupportTests(unittest.TestCase):
    """Reverse proxy de confiance : en-têtes X-Forwarded-* et cookie Secure."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def _app(self):
        app = Flask(__name__)
        app.secret_key = "proxy-test-secret-0123456789abcdef"
        app.config["TESTING"] = True

        @app.route("/secret")
        @admin_required
        def secret():
            return "ok"

        @app.route("/scheme")
        def scheme():
            return "%s %s" % (request.is_secure, request.remote_addr)

        init_admin_auth(app, data_dir=self._tmp.name, app_name="proxytest")
        ok, message = app.extensions["fabsuite_auth"].reset_password(
            TEST_PASSWORD
        )
        self.assertTrue(ok, message)
        data_path = os.path.join(self._tmp.name, "admin_auth.json")
        with open(data_path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["session_version"] = 0
        data.pop("password_changed_at", None)
        with open(data_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return app

    def _login(self, client):
        response = client.post(
            "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
        )
        self.assertEqual(response.status_code, 302)

    def _get(self, client, path, peer, proto="https", forwarded="203.0.113.9"):
        return client.get(
            path,
            headers={"X-Forwarded-Proto": proto,
                     "X-Forwarded-For": forwarded},
            environ_overrides={"REMOTE_ADDR": peer},
        )

    def test_sans_proxy_declare_rien_ne_change(self):
        app = self._app()
        client = app.test_client()
        self._login(client)
        response = self._get(client, "/secret", "192.168.1.50")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Secure", response.headers.get("Set-Cookie", ""))
        self.assertEqual(self._get(client, "/scheme", "192.168.1.50").data,
                         b"False 192.168.1.50")

    def test_proxy_de_confiance_force_https_et_cookie_secure(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "172.28.0.0/16"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            response = self._get(client, "/secret", "172.28.0.2")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Secure", response.headers.get("Set-Cookie", ""))
            self.assertEqual(
                self._get(client, "/scheme", "172.28.0.2").data,
                b"True 203.0.113.9",
            )

    def test_pair_hors_reseau_de_confiance_non_cru(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "172.28.0.0/16"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            response = self._get(client, "/secret", "192.168.1.50")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Secure", response.headers.get("Set-Cookie", ""))
            self.assertEqual(
                self._get(client, "/scheme", "192.168.1.50").data,
                b"False 192.168.1.50",
            )

    def test_entree_illisible_ignoree(self):
        with patch.dict(os.environ, {"TRUSTED_PROXIES": "pas-un-reseau"}):
            app = self._app()
            client = app.test_client()
            self._login(client)
            self.assertEqual(
                self._get(client, "/scheme", "172.28.0.2").data,
                b"False 172.28.0.2",
            )


if __name__ == "__main__":
    unittest.main()
